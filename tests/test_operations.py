from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import json
from customer_test_support import CustomerTestCase
from ai_test_support import write_config, response_body
from database.db import session_scope, initialize_database
from database.models import Customer, User
from database.operations_models import OperationsPlan
from database.product_models import utcnow
from domain.customers import CustomerDraft
from domain.products import ProductDraft
from domain.ad_performance import PerformanceDraft
from domain.operations import SECTIONS, validate_plan
from domain.ai_analysis import AIError
from services.product_service import ProductService
from services.ad_performance_service import AdPerformanceService
from services.operations_service import OperationsService
from services.operations_ai_service import OperationsAIService
from services.growth_dashboard_service import GrowthDashboardService, GrowthError


def plan_for(snapshot):
    return {label: [{"id": r["id"], "reason": "根据已录入数据安排。", "action": r["action"]}
                    for r in snapshot[key][:10]] for label, key in SECTIONS.items()}


class OperationsTests(CustomerTestCase):
    def setUp(self):
        super().setUp()
        self.ops = OperationsService(self.engine, self.sales)
        self.now = datetime.now().astimezone()
        self.products = ProductService(self.engine, self.sales)
        self.product = self.products.create_product(ProductDraft("Product A", target_market="US", features="Lightweight"))
        self.ads = AdPerformanceService(self.engine, self.sales)

    def customer(self, name, hours, **kwargs):
        c = self.sales_service.create_customer(CustomerDraft(name, **kwargs))
        with session_scope(self.engine) as session:
            session.get(Customer, c.id).created_time = (self.now - timedelta(hours=hours)).astimezone(timezone.utc).replace(tzinfo=None)
        return c

    def ad(self, days, spend, revenue, **kwargs):
        return self.ads.create_record(PerformanceDraft("Ad A", self.now.date()-timedelta(days=days), "US", self.product.id,
             Decimal(spend), 1000, 100, 10, 2, Decimal(revenue), **kwargs))

    def test_john_and_exact_reminder_boundaries_exclude_closed_and_invalid(self):
        john = self.customer("John", 168, country="US", customer_type="B端批发客户")
        self.customer("Three", 72); self.customer("One", 24); self.customer("Fresh", 23)
        self.customer("Won", 200, status="成交"); self.customer("Lost", 200, status="流失")
        self.customer("Invalid", 200, customer_type="无效客户")
        self.customer("Negotiating", 1, status="谈判中")
        s = self.ops.snapshot(now=self.now)
        self.assertEqual([r["level"] for r in s["followups"]], ["沉睡客户", "重点提醒", "提醒"])
        self.assertEqual(s["customers"][0]["id"], john.id)
        self.assertIn("新品目录", s["customers"][0]["action"])
        self.assertIn("从未记录联系", s["customers"][0]["reference"])
        self.assertIn("Negotiating", [r["name"] for r in s["customers"]])
        self.sales_service.record_contact(john.id)
        self.assertNotIn(john.id, [r["id"] for r in self.ops.snapshot()["followups"]])

    def test_roi_aggregate_comparison_excludes_today_currency_and_old_data(self):
        self.ad(14, 100, 400); self.ad(8, 300, 800)
        self.ad(7, 100, 200); self.ad(1, 100, 100)
        self.ad(0, 1, 9999); self.ad(15, 1, 9999); self.ad(1, 1, 9999, currency="EUR")
        s = self.ops.snapshot(now=self.now); ad = s["ads"][0]
        self.assertEqual(len(s["ads"]), 1)
        self.assertEqual(ad["previous"]["metrics"]["ROI"], Decimal(200))
        self.assertEqual(ad["recent"]["metrics"]["ROI"], Decimal(50))
        self.assertEqual(ad["roi_change_pp"], Decimal(-150))
        self.assertEqual(ad["recent"]["days_recorded"], 2)
        self.assertIn("下降", ad["action"])
        self.assertIn("下降", s["products"][0]["action"])

    def test_missing_period_and_zero_spend_are_not_a_decline(self):
        self.ad(1, 0, 100)
        s = self.ops.snapshot(now=self.now)
        self.assertIsNone(s["ads"][0]["roi_change_pp"])
        self.assertIsNone(s["products"][0]["recent"]["metrics"]["ROI"])
        self.assertIn("数据不足", s["products"][0]["action"])
        self.assertEqual(s["ads"][0]["previous"]["days_recorded"], 0)

    def test_ownership_and_same_named_ads_remain_separate(self):
        self.customer("Own", 200); self.service.create_customer(CustomerDraft("Admin only"))
        self.ad(1, 100, 50)
        AdPerformanceService(self.engine, self.admin).create_record(PerformanceDraft("Ad A", self.now.date()-timedelta(days=1), "US", self.product.id, Decimal(100), 100, 10, 1, 1, Decimal(999)))
        self.assertEqual(len(self.ops.snapshot()["ads"]), 1)
        self.assertEqual(len(OperationsService(self.engine, self.admin).snapshot()["ads"]), 2)
        other = OperationsService(self.engine, self.other).snapshot()
        self.assertTrue(all(not other[key] for key in SECTIONS.values()))
        self.assertNotIn("Admin only", str(self.ops.snapshot()))

    def test_separate_history_daily_deduplication_failure_retry_and_invalid_reference(self):
        s = self.ops.snapshot(); claim = self.ops.claim(s, "model")
        bad = plan_for(s); bad["推荐推广产品"][0]["id"] = 999999
        with self.assertRaises(AIError): self.ops.finish(*claim, bad)
        self.ops.finish(*claim)
        self.assertIsNone(self.ops.claim(s, "model"))
        retry = self.ops.claim(s, "model", True); self.ops.finish(*retry, plan_for(s))
        self.assertIsNone(self.ops.claim(s, "model", True))
        self.assertEqual(len(self.ops.list_reports()), 1)
        self.assertEqual(GrowthDashboardService(self.engine, self.sales).list_reports(), [])
        self.assertIsNotNone(self.ops.claim(self.ops.snapshot("EUR"), "model"))

    def test_expired_lease_and_role_downgrade(self):
        s = self.ops.snapshot(); old = self.ops.claim(s, "model")
        with session_scope(self.engine) as session:
            session.get(OperationsPlan, old[0]).updated_time = utcnow()-timedelta(minutes=6)
        new = self.ops.claim(s, "model")
        with self.assertRaises(GrowthError): self.ops.finish(*old, plan_for(s))
        self.ops.finish(*new, plan_for(s))
        with self.assertRaises(GrowthError): OperationsService(self.engine, self.other).get_report(new[0])
        admin = OperationsService(self.engine, self.admin); snapshot = admin.snapshot(); claim = admin.claim(snapshot, "model")
        admin.finish(*claim, plan_for(snapshot))
        with session_scope(self.engine) as session: session.get(User, self.admin.id).role = "sales"
        self.assertEqual(admin.list_reports(), [])
        with self.assertRaises(GrowthError): admin.get_report(claim[0])
        with self.assertRaises(GrowthError): admin.claim(snapshot, "model")

    def test_upgrade_and_immutable_plan_survives_product_edits(self):
        OperationsPlan.__table__.drop(self.engine)
        for _ in range(2):
            engine = initialize_database(self.path); engine.dispose()
        s = self.ops.snapshot(); claim = self.ops.claim(s, "model"); self.ops.finish(*claim, plan_for(s))
        self.products.update_product(self.product.id, 1, ProductDraft("Changed"))
        engine = initialize_database(self.path)
        try:
            old = OperationsService(engine, self.sales).get_report(claim[0])
            self.assertEqual(old["snapshot"]["products"][0]["name"], "Product A")
        finally: engine.dispose()

    def test_ai_schema_privacy_and_empty_data(self):
        self.customer("PRIVATE-NAME", 200, whatsapp="123456789", notes="PRIVATE-NOTES")
        config = Path(self.temp.name)/"ai.ini"; write_config(config)
        ai = OperationsAIService(config); s = self.ops.snapshot()
        content = json.loads(ai.prepare_request(s).body)["messages"][1]["content"]
        for secret in ("PRIVATE-NAME", "PRIVATE-NOTES", "123456789"): self.assertNotIn(secret, content)
        self.assertEqual(ai.parse_response(200, response_body(plan_for(s))), plan_for(s))
        for bad in ({}, {**plan_for(s), "今日重点客户": [{"id": True, "reason": "x", "action": "y"}]},
                    {**plan_for(s), "推荐推广产品": plan_for(s)["推荐推广产品"]*2}):
            with self.assertRaises(AIError): validate_plan(json.dumps(bad))
        empty = OperationsService(self.engine, self.other).snapshot()
        self.assertTrue(all(not v for v in validate_plan(json.dumps(plan_for(empty))).values()))

    def test_limits_and_timezone_boundary(self):
        with self.assertRaises(GrowthError): self.ops.snapshot(now=datetime(2026, 9, 28))
        for i in range(33): self.customer(f"Customer {i}", 200+i)
        s = self.ops.snapshot(now=self.now)
        self.assertEqual(s["counts"]["followups"], 33)
        self.assertEqual(len(s["followups"]), 30)
        local = datetime(2026, 9, 28, 0, 5, tzinfo=timezone(timedelta(hours=8)))
        self.assertEqual(self.ops.snapshot(now=local)["period_recent"], "2026-09-21 至 2026-09-27")
