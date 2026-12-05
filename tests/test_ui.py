"""Headless Qt tests with real services and an isolated SQLite database."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialog, QLineEdit

from database.db import initialize_database
from services.auth_service import AuthService
from ui.create_user import CreateUserDialog
from ui.dashboard import DashboardWindow
from ui.login import LoginDialog


class LoginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "accounts.db"
        self.engine = initialize_database(self.path)
        self.service = AuthService(self.engine)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.engine.dispose)

    def dialog(self, first_run=False):
        dialog = LoginDialog("Test CRM", self.service, first_run=first_run)
        self.addCleanup(dialog.close)
        return dialog

    def test_setup_requires_matching_passwords_then_login(self):
        dialog = self.dialog(first_run=True)
        dialog.username_input.setText("admin")
        dialog.password_input.setText("test-password")
        dialog.confirm_input.setText("mismatch")
        dialog.submit_button.click()
        self.assertFalse(self.service.has_users())
        dialog.confirm_input.setText("test-password")
        dialog.submit_button.click()
        self.assertTrue(self.service.has_users())
        self.assertFalse(dialog.first_run)
        self.assertIsNone(dialog.current_user)
        self.assertEqual(dialog.password_input.text(), "")
        dialog.password_input.setText("test-password")
        dialog.submit_button.click()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(dialog.current_user.role, "admin")

    def test_failed_login_stays_in_dialog(self):
        self.service.bootstrap_admin("admin", "test-password")
        dialog = self.dialog()
        self.assertEqual(dialog.password_input.echoMode(), QLineEdit.EchoMode.Password)
        for username, password in (("", ""), ("admin", "wrong"), ("unknown", "test-password")):
            dialog.username_input.setText(username)
            dialog.password_input.setText(password)
            dialog.submit_button.click()
            self.assertIsNone(dialog.current_user)
            self.assertNotEqual(dialog.result(), QDialog.DialogCode.Accepted)
            self.assertTrue(dialog.message.text())

    def test_enter_submits_login(self):
        self.service.bootstrap_admin("admin", "test-password")
        dialog = self.dialog()
        dialog.show()
        dialog.username_input.setText("admin")
        dialog.password_input.setText("test-password")
        QTest.keyClick(dialog.password_input, Qt.Key.Key_Return)
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)

    def test_dashboard_and_account_creation(self):
        admin = self.service.bootstrap_admin("admin", "test-password")
        create = CreateUserDialog(self.service, admin)
        self.addCleanup(create.close)
        create.username_input.setText("sales")
        create.password_input.setText("test-password")
        create.confirm_input.setText("test-password")
        create.submit_button.click()
        sales = self.service.authenticate("sales", "test-password")
        self.assertEqual(sales.role, "sales")
        for user in (admin, sales):
            window = DashboardWindow("Test CRM", "0.2.0", self.path, user, self.service)
            self.addCleanup(window.close)
            self.assertIn(user.role_label, window.user_label.text())
            self.assertEqual(window.create_user_button is not None, user.role == "admin")

    def test_service_failure_is_displayed_without_accepting(self):
        dialog = self.dialog()
        dialog.username_input.setText("admin")
        dialog.password_input.setText("test-password")
        with patch.object(self.service, "authenticate", side_effect=RuntimeError("private database details")):
            with self.assertLogs("ui.login", level="ERROR"):
                dialog.submit_button.click()
        self.assertIsNone(dialog.current_user)
        self.assertNotIn("private", dialog.message.text())
        self.assertTrue(dialog.submit_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
