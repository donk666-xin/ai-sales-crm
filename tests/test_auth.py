"""Account regression tests using isolated, temporary SQLite databases."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest

from sqlalchemy import inspect, select

from database.db import initialize_database, session_scope
from database.models import User
from services.auth_service import AuthError, AuthService, UserInfo
from services.password_service import hash_password, verify_password


class PasswordTests(unittest.TestCase):
    def test_salted_hashes_and_verification(self):
        first, second = hash_password("test-password"), hash_password("test-password")
        self.assertNotEqual(first, second)
        self.assertTrue(verify_password("test-password", first))
        self.assertFalse(verify_password("wrong-password", first))

    def test_malformed_hash_rejected(self):
        for value in ("plaintext", "pbkdf2_sha256$bad$salt$hash", "pbkdf2_sha256$9999999999$00$00"):
            self.assertFalse(verify_password("test-password", value))


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "accounts.db"
        self.engine = initialize_database(self.path)
        self.service = AuthService(self.engine)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.engine.dispose)

    def admin(self):
        return self.service.bootstrap_admin("Admin", "admin-test-password")

    def test_schema_and_bootstrap(self):
        columns = {column["name"] for column in inspect(self.engine).get_columns("users")}
        self.assertEqual(columns, {"id", "username", "password", "role", "created_time"})
        self.assertFalse(self.service.has_users())
        admin = self.admin()
        self.assertEqual(admin.role, "admin")
        self.assertTrue(self.service.has_users())
        with session_scope(self.engine) as session:
            user = session.get(User, admin.id)
            self.assertIsNotNone(user.created_time)
            self.assertNotEqual(user.password, "admin-test-password")
            self.assertTrue(verify_password("admin-test-password", user.password))

    def test_bootstrap_cannot_be_repeated(self):
        self.admin()
        with self.assertRaises(AuthError):
            self.service.bootstrap_admin("other", "another-password")

    def test_competing_bootstrap_creates_only_one_account(self):
        def create(name):
            try:
                self.service.bootstrap_admin(name, "test-password")
                return True
            except AuthError:
                return False

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(create, ("first", "second")))
        self.assertEqual(sorted(results), [False, True])

    def test_login_normalizes_username_but_not_password(self):
        admin = self.admin()
        self.assertEqual(self.service.authenticate(" ADMIN ", "admin-test-password"), admin)
        with self.assertRaises(AuthError):
            self.service.authenticate("admin", "admin-test-password ")

    def test_unknown_user_and_wrong_password_have_same_error(self):
        self.admin()
        messages = []
        for username in ("admin", "missing", "'OR'1'='1"):
            with self.assertRaises(AuthError) as error:
                self.service.authenticate(username, "wrong-password")
            messages.append(str(error.exception))
        self.assertEqual(len(set(messages)), 1)
        self.assertTrue(self.service.has_users())

    def test_create_both_roles_and_duplicate_rollback(self):
        admin = self.admin()
        for role in ("admin", "sales"):
            user = self.service.create_user(admin, role + "2", "test-password", role)
            self.assertEqual(self.service.authenticate(user.username, "test-password").role, role)
        with self.assertRaises(AuthError):
            self.service.create_user(admin, " SALES2 ", "test-password", "sales")
        self.service.create_user(admin, "after-error", "test-password", "sales")

    def test_sales_and_forged_role_cannot_create_user(self):
        sales = self.service.create_user(self.admin(), "sales", "test-password", "sales")
        for actor in (sales, UserInfo(sales.id, sales.username, "admin"), UserInfo(9999, "ghost", "admin"), None):
            with self.assertRaises(AuthError):
                self.service.create_user(actor, "blocked", "test-password", "admin")

    def test_invalid_account_input(self):
        admin = self.admin()
        for username, password, role in (
            ("", "test-password", "sales"),
            ("two words", "test-password", "sales"),
            ("x" * 65, "test-password", "sales"),
            ("name", "short", "sales"),
            ("name", " " * 8, "sales"),
            ("name", "x" * 129, "sales"),
            ("name", "test-password", "unknown"),
        ):
            with self.subTest(username=username, role=role), self.assertRaises(AuthError):
                self.service.create_user(admin, username, password, role)

    def test_reinitialize_preserves_users(self):
        admin = self.admin()
        second_engine = initialize_database(self.path)
        try:
            self.assertEqual(AuthService(second_engine).authenticate("admin", "admin-test-password"), admin)
        finally:
            second_engine.dispose()

    def test_corrupt_hash_rejected(self):
        admin = self.admin()
        with session_scope(self.engine) as session:
            session.get(User, admin.id).password = "corrupt"
        with self.assertRaises(AuthError):
            self.service.authenticate("admin", "admin-test-password")

    def test_transaction_rolls_back(self):
        with self.assertRaises(RuntimeError):
            with session_scope(self.engine) as session:
                session.add(User(username="rollback", password="test-only", role="sales"))
                session.flush()
                raise RuntimeError("rollback")
        with session_scope(self.engine) as session:
            self.assertIsNone(session.scalar(select(User)))


if __name__ == "__main__":
    unittest.main()
