from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import URL, create_engine, inspect

from customer_test_support import CustomerTestCase
from database.db import initialize_database, session_scope
from database.models import Customer, User
from domain.customers import CUSTOMER_STATUSES, CUSTOMER_TYPES, CustomerDraft, CustomerFilters
from services.auth_service import UserInfo
from services.customer_service import CustomerError, CustomerService


class CustomerServiceTests(CustomerTestCase):
    def test_schema_and_all_fields_round_trip(self):
        self.assertEqual({c["name"] for c in inspect(self.engine).get_columns("customers")}, {
            "id", "name", "whatsapp", "country", "source", "customer_type", "product_interest",
            "estimated_order_amount", "status", "last_contact_time", "notes", "created_time", "owner_id", "deal_amount", "closed_time",
        })
        contacted = datetime(2026, 9, 27, 12, 30, tzinfo=timezone(timedelta(hours=8)))
        draft = CustomerDraft(
            name=" 测试客户 ", whatsapp="+1 (202) 555-0123", country="美国", source="Facebook",
            customer_type="B端批发客户", product_interest="批发产品", estimated_order_amount=Decimal("1234.56"),
            status="报价中", last_contact_time=contacted, notes="第一行\n第二行",
        )
        customer = self.service.create_customer(draft)
        self.assertEqual(customer.name, "测试客户")
        self.assertEqual(customer.whatsapp, "+12025550123")
        self.assertEqual(customer.last_contact_time, contacted)
        self.assertEqual(customer.created_time.tzinfo, timezone.utc)
        self.assertEqual(customer.owner_id, self.admin.id)
        self.assertEqual(self.service.get_customer(customer.id), customer)
        with session_scope(self.engine) as session:
            self.assertEqual(session.get(Customer, customer.id).estimated_order_amount, 123456)

    def test_edit_delete_and_missing_customer(self):
        customer = self.service.create_customer(CustomerDraft("Original"))
        edited = self.service.update_customer(customer.id, CustomerDraft("Edited", status="成交", notes="完成"))
        self.assertEqual(edited.name, "Edited")
        self.assertEqual(edited.status, "成交")
        self.assertEqual(edited.created_time, customer.created_time)
        self.assertEqual(edited.owner_id, customer.owner_id)
        self.service.delete_customer(customer.id)
        self.assertEqual(self.service.list_customers(), [])
        for action in (
            lambda: self.service.get_customer(customer.id),
            lambda: self.service.update_customer(customer.id, CustomerDraft("gone")),
            lambda: self.service.delete_customer(customer.id),
        ):
            with self.assertRaises(CustomerError):
                action()

    def test_all_types_and_statuses(self):
        for kind in CUSTOMER_TYPES:
            for status in CUSTOMER_STATUSES:
                customer = self.service.create_customer(CustomerDraft("组合", customer_type=kind, status=status))
                self.assertEqual((customer.customer_type, customer.status), (kind, status))

    def test_combined_filters_and_literal_search(self):
        match = self.service.create_customer(CustomerDraft("Alice_100%", country="美国", source="Facebook", status="报价中"))
        self.service.create_customer(CustomerDraft("AliceX100Y", country="美国", source="WhatsApp"))
        self.service.create_customer(CustomerDraft("Bob", country="英国", source="Facebook", customer_type="C端零售客户"))
        result = self.service.list_customers(CustomerFilters(
            keyword="ALICE", country="美国", source="Facebook", customer_type="B端批发客户", status="报价中"
        ))
        self.assertEqual([item.id for item in result], [match.id])
        for literal in ("_", "%", "Alice_100%"):
            self.assertEqual([c.id for c in self.service.list_customers(CustomerFilters(keyword=literal))], [match.id])
        self.assertEqual(self.service.list_customers(CustomerFilters(keyword="' OR 1=1 --")), [])
        self.assertEqual(len(self.service.list_customers(CustomerFilters())), 3)

    def test_keyword_searches_every_supported_field(self):
        for field, value in (("name", "Alice"), ("whatsapp", "+12025550123"), ("country", "美国"),
                             ("source", "Facebook"), ("product_interest", "服装"), ("notes", "需要目录")):
            draft = replace(CustomerDraft("Customer"), **{field: value})
            customer = self.service.create_customer(draft)
            ids = [item.id for item in self.service.list_customers(CustomerFilters(keyword=value))]
            self.assertIn(customer.id, ids)

    def test_invalid_input_does_not_write(self):
        for changes in (
            {"name": " "}, {"name": "x" * 101}, {"whatsapp": "abc"}, {"whatsapp": "1" * 16},
            {"estimated_order_amount": "-1"}, {"estimated_order_amount": "1.001"},
            {"estimated_order_amount": "NaN"}, {"estimated_order_amount": "Infinity"},
            {"estimated_order_amount": "1000000000"}, {"customer_type": "unknown"},
            {"status": "unknown"}, {"last_contact_time": datetime(2026, 1, 1)},
            {"notes": "x" * 5001}, {"notes": "bad\x00data"},
        ):
            with self.subTest(changes=changes), self.assertRaises(CustomerError):
                self.service.create_customer(replace(CustomerDraft("Valid"), **changes))
        self.assertEqual(self.service.list_customers(), [])

    def test_invalid_edit_preserves_original(self):
        customer = self.service.create_customer(CustomerDraft("Original"))
        with self.assertRaises(CustomerError):
            self.service.update_customer(customer.id, CustomerDraft("", estimated_order_amount=Decimal("-1")))
        self.assertEqual(self.service.get_customer(customer.id), customer)

    def test_optional_contact_can_be_cleared_and_cents_are_exact(self):
        customer = self.service.create_customer(CustomerDraft("A", last_contact_time=datetime.now(timezone.utc)))
        for amount in ("0.00", "0.01", "123456789.12", "999999999.99"):
            updated = self.service.update_customer(customer.id, CustomerDraft("A", estimated_order_amount=Decimal(amount)))
            self.assertIsNone(updated.last_contact_time)
            self.assertEqual(updated.estimated_order_amount, Decimal(amount))

    def test_sales_scope_and_service_authorization(self):
        mine = self.sales_service.create_customer(CustomerDraft("Mine"))
        theirs = self.other_service.create_customer(CustomerDraft("Theirs"))
        self.assertEqual([item.id for item in self.sales_service.list_customers()], [mine.id])
        self.assertEqual(len(self.service.list_customers()), 2)
        forged = CustomerService(self.engine, UserInfo(self.sales.id, "sales", "admin"))
        for service in (self.sales_service, forged):
            for action in (
                lambda: service.get_customer(theirs.id),
                lambda: service.update_customer(theirs.id, CustomerDraft("Stolen")),
                lambda: service.delete_customer(theirs.id),
            ):
                with self.assertRaises(CustomerError):
                    action()
        self.service.update_customer(theirs.id, CustomerDraft("Admin edit"))
        self.assertEqual(self.service.get_customer(theirs.id).owner_id, self.other.id)
        self.sales_service.update_customer(mine.id, CustomerDraft("Own edit"))
        self.sales_service.delete_customer(mine.id)

    def test_invalid_actor_and_role_changes_are_rechecked(self):
        missing = CustomerService(self.engine, UserInfo(9999, "missing", "admin"))
        with self.assertRaises(CustomerError):
            missing.create_customer(CustomerDraft("No owner"))
        self.sales_service.create_customer(CustomerDraft("Sales-owned"))
        with session_scope(self.engine) as session:
            session.get(User, self.admin.id).role = "sales"
        self.assertEqual(self.service.list_customers(), [])

    def test_reinitialization_preserves_users_and_customers(self):
        customer = self.service.create_customer(CustomerDraft("Persistent"))
        other_engine = initialize_database(self.path)
        try:
            self.assertEqual(CustomerService(other_engine, self.admin).get_customer(customer.id), customer)
            with session_scope(other_engine) as session:
                self.assertEqual(session.get(User, self.admin.id).username, "admin")
        finally:
            other_engine.dispose()

    def test_upgrade_from_user_only_database(self):
        path = self.path.parent / "phase2.db"
        old_engine = create_engine(URL.create("sqlite", database=str(path)))
        try:
            User.__table__.create(old_engine)
            with session_scope(old_engine) as session:
                user = User(username="existing", password="existing-hash", role="admin")
                session.add(user)
        finally:
            old_engine.dispose()
        upgraded = initialize_database(path)
        try:
            self.assertIn("customers", inspect(upgraded).get_table_names())
            with session_scope(upgraded) as session:
                self.assertEqual(session.get(User, 1).password, "existing-hash")
        finally:
            upgraded.dispose()
