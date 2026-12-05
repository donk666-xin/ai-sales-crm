"""Sales aggregation, threshold boundaries, deal lifecycle and legacy upgrades."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import URL, create_engine, inspect, text

from customer_test_support import CustomerTestCase
from database.db import initialize_database, session_scope
from database.models import Customer, User
from domain.customers import CustomerData, CustomerDraft
from services.customer_service import CustomerError, CustomerService
from services.sales_service import SalesService


class SalesTests(CustomerTestCase):
    def test_reminder_boundaries_priority_and_exclusions(self):
        now = datetime(2025, 6, 1, tzinfo=timezone.utc)
        baseline = CustomerData("Lead", created_time=now - timedelta(days=20), id=1)
        for delta, expected in (
            (timedelta(hours=24) - timedelta(microseconds=1), None),
            (timedelta(hours=24), "提醒"),
            (timedelta(days=3) - timedelta(microseconds=1), "提醒"),
            (timedelta(days=3), "重点提醒"),
            (timedelta(days=7) - timedelta(microseconds=1), "重点提醒"),
            (timedelta(days=7), "沉睡客户"), (timedelta(days=30), "沉睡客户"),
            (timedelta(days=-1), None),
        ):
            with self.subTest(delta=delta):
                reminders = SalesService.reminders([replace(baseline, last_contact_time=now-delta)], now)
                self.assertEqual(reminders[0].level if reminders else None, expected)
                self.assertLessEqual(len(reminders), 1)
        self.assertEqual(SalesService.reminders([baseline], now)[0].level, "沉睡客户")
        for changes in ({"status": "成交"}, {"status": "流失"}, {"customer_type": "无效客户"}):
            self.assertEqual(SalesService.reminders([replace(baseline, **changes)], now), ())
        reminders = SalesService.reminders([
            replace(baseline, id=2, last_contact_time=now-timedelta(days=1)), baseline
        ], now)
        self.assertEqual([item.customer.id for item in reminders], [1, 2])

    def test_empty_snapshot_and_invalid_year(self):
        service = SalesService(self.service)
        snapshot = service.snapshot(2025)
        self.assertEqual(snapshot.metrics.total, 0)
        self.assertEqual(snapshot.metrics.conversion_rate, Decimal("0.00"))
        self.assertEqual(snapshot.metrics.deal_amount, Decimal("0.00"))
        self.assertEqual(len(snapshot.monthly), 12)
        self.assertTrue(all(row.new_customers == row.won == 0 for row in snapshot.monthly))
        for year in (1899, 10000, True, "2025"):
            with self.assertRaises(CustomerError):
                service.snapshot(year)

    def test_totals_dimensions_and_actual_amount_not_estimates(self):
        self.service.create_customer(CustomerDraft("Wholesale", country="美国", source="Facebook", status="成交", estimated_order_amount=Decimal("9000"), deal_amount=Decimal("0.10")))
        self.service.create_customer(CustomerDraft("Retail", country="美国", source="WhatsApp", customer_type="C端零售客户", status="成交", deal_amount=Decimal("0.20")))
        self.service.create_customer(CustomerDraft("Invalid", customer_type="无效客户"))
        snapshot = SalesService(self.service).snapshot(2025)
        self.assertEqual((snapshot.metrics.total, snapshot.metrics.wholesale, snapshot.metrics.retail, snapshot.metrics.won), (3, 1, 1, 2))
        self.assertEqual(snapshot.metrics.deal_amount, Decimal("0.30"))
        self.assertEqual(snapshot.metrics.conversion_rate, Decimal("66.67"))
        countries = {row.name: row.metrics for row in snapshot.countries}
        self.assertEqual(countries["美国"].total, 2)
        self.assertEqual(countries["美国"].conversion_rate, Decimal("100.00"))
        self.assertEqual(countries["（未填写）"].total, 1)
        self.assertEqual(sum(row.metrics.total for row in snapshot.sources), 3)
        self.assertEqual(sum(row.metrics.deal_amount for row in snapshot.sources), Decimal("0.30"))

    def test_local_months_use_creation_and_closing_dates_independently(self):
        customer = self.service.create_customer(CustomerDraft("跨月", status="成交", deal_amount=Decimal("88.88"), closed_time=datetime(2025, 2, 28, 17, tzinfo=timezone.utc)))
        with session_scope(self.engine) as session:
            session.get(Customer, customer.id).created_time = datetime(2024, 12, 31, 17)
        service = SalesService(self.service, reporting_timezone=timezone(timedelta(hours=8)))
        snapshot = service.snapshot(2025)
        self.assertEqual(snapshot.monthly[0].new_customers, 1)
        self.assertEqual(snapshot.monthly[0].won, 0)
        self.assertEqual(snapshot.monthly[2].won, 1)
        self.assertEqual(snapshot.monthly[2].deal_amount, Decimal("88.88"))
        self.assertEqual(sum(row.new_customers for row in service.snapshot(2024).monthly), 0)

    def test_deal_lifecycle_and_reopening(self):
        customer = self.service.create_customer(CustomerDraft("Lifecycle"))
        won = self.service.update_customer(customer.id, CustomerDraft("Lifecycle", status="成交", deal_amount=Decimal("123.45")))
        self.assertIsNotNone(won.closed_time)
        edited = self.service.update_customer(customer.id, CustomerDraft("Lifecycle", status="成交", deal_amount=Decimal("150.01")))
        self.assertEqual(won.closed_time, edited.closed_time)
        self.assertEqual(SalesService(self.service).snapshot().metrics.deal_amount, Decimal("150.01"))
        reopened = self.service.update_customer(customer.id, CustomerDraft("Lifecycle", status="谈判中"))
        self.assertIsNone(reopened.closed_time)
        self.assertIsNone(reopened.deal_amount)
        self.assertEqual(SalesService(self.service).snapshot().metrics.won, 0)

    def test_unknown_amount_is_not_zero_and_missing_dates_not_assumed(self):
        customer = self.service.create_customer(CustomerDraft("Historical", status="成交", estimated_order_amount=Decimal("9999")))
        with session_scope(self.engine) as session:
            session.get(Customer, customer.id).closed_time = None
        snapshot = SalesService(self.service).snapshot()
        self.assertEqual(snapshot.metrics.won, 1)
        self.assertEqual(snapshot.metrics.missing_deal_amount, 1)
        self.assertEqual(snapshot.metrics.missing_closed_time, 1)
        self.assertEqual(snapshot.metrics.deal_amount, Decimal("0"))
        self.assertEqual(sum(row.won for row in snapshot.monthly), 0)
        edited = self.service.update_customer(customer.id, CustomerDraft("Historical", status="成交"))
        self.assertIsNone(edited.closed_time)

    def test_invalid_deal_values_and_future_time_are_rejected(self):
        for changes in (
            {"deal_amount": Decimal("-1")}, {"deal_amount": Decimal("1.001")},
            {"deal_amount": Decimal("NaN")}, {"closed_time": datetime(2025, 1, 1)},
            {"closed_time": datetime.now(timezone.utc) + timedelta(days=1)},
        ):
            with self.assertRaises(CustomerError):
                self.service.create_customer(replace(CustomerDraft("Bad", status="成交"), **changes))
        with self.assertRaises(CustomerError):
            self.service.create_customer(CustomerDraft("Not won", deal_amount=Decimal("10")))
        self.assertEqual(self.service.list_customers(), [])

    def test_record_contact_and_permissions(self):
        customer = self.sales_service.create_customer(CustomerDraft("Sales", last_contact_time=datetime.now(timezone.utc)-timedelta(days=8)))
        snapshot = SalesService(self.sales_service).snapshot()
        self.assertEqual(len(snapshot.reminders), 1)
        contacted = self.sales_service.record_contact(customer.id)
        self.assertEqual(contacted.status, "已联系")
        self.assertGreater(contacted.last_contact_time, customer.last_contact_time)
        self.assertEqual(SalesService(self.sales_service).snapshot().reminders, ())
        self.assertEqual(SalesService(self.other_service).snapshot().metrics.total, 0)
        with self.assertRaises(CustomerError):
            self.other_service.record_contact(customer.id)
        self.service.create_customer(CustomerDraft("Admin", status="成交", deal_amount=Decimal("5")))
        self.assertEqual(SalesService(self.service).snapshot().metrics.total, 2)
        self.assertEqual(SalesService(self.sales_service).snapshot().metrics.deal_amount, Decimal("0"))

    def test_migrate_phase5_database_preserves_values_and_is_idempotent(self):
        path = self.path.parent / "phase5.db"
        old = create_engine(URL.create("sqlite", database=str(path)))
        try:
            User.__table__.create(old)
            with old.begin() as connection:
                connection.execute(text("INSERT INTO users (id, username, password, role, created_time) VALUES (1, 'legacy', 'hash', 'admin', '2025-01-01')"))
                connection.execute(text("""CREATE TABLE customers (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL, whatsapp TEXT NOT NULL, country TEXT NOT NULL,
                    source TEXT NOT NULL, customer_type TEXT NOT NULL, product_interest TEXT NOT NULL,
                    estimated_order_amount INTEGER NOT NULL, status TEXT NOT NULL, last_contact_time DATETIME,
                    notes TEXT NOT NULL, created_time DATETIME NOT NULL, owner_id INTEGER NOT NULL REFERENCES users(id)
                )"""))
                connection.execute(text("""INSERT INTO customers VALUES
                    (1, 'Legacy', '+12025550123', 'US', 'Facebook', 'B端批发客户', 'Shoes', 12345,
                     '成交', NULL, 'preserve me', '2025-01-01', 1)"""))
        finally:
            old.dispose()
        for _ in range(2):
            upgraded = initialize_database(path)
            try:
                self.assertIn("deal_amount", {column["name"] for column in inspect(upgraded).get_columns("customers")})
                legacy = CustomerService(upgraded, replace(self.admin, id=1)).get_customer(1)
                self.assertEqual(legacy.notes, "preserve me")
                self.assertEqual(legacy.estimated_order_amount, Decimal("123.45"))
                self.assertIsNone(legacy.deal_amount)
                self.assertIsNone(legacy.closed_time)
            finally:
                upgraded.dispose()
