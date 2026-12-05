"""Cross-module persistence starting with an actual legacy schema."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4
from sqlalchemy import text
from database.db import initialize_database
from domain.products import ProductDraft, ANALYSIS_FIELDS
from domain.personas import PERSONA_FIELDS
from domain.ad_performance import PerformanceDraft
from domain.customers import CustomerDraft
from domain.growth_dashboard import FIELDS
from scripts.release_test_support import create_legacy_database
from services.auth_service import AuthService
from services.customer_service import CustomerService
from services.product_service import ProductService
from services.persona_service import PersonaService
from services.ad_strategy_service import AdStrategyService
from services.ad_performance_service import AdPerformanceService
from services.growth_dashboard_service import GrowthDashboardService
from services.operations_service import OperationsService
from test_ad_strategy import INPUTS, RESULT
from test_operations import plan_for


class ReleaseIntegrationTests(unittest.TestCase):
    def test_legacy_login_to_all_growth_modules_and_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"legacy.db"
            users_before, customers_before = create_legacy_database(path)
            engine = initialize_database(path)
            try:
                actor = AuthService(engine).authenticate("legacy-admin", "Legacy-Test-123")
                crm = CustomerService(engine, actor)
                original = crm.get_customer(1)
                self.assertEqual(original.estimated_order_amount, Decimal("123.45"))
                self.assertIsNone(original.deal_amount)
                new = crm.create_customer(CustomerDraft("John", country="US", customer_type="B端批发客户",
                    last_contact_time=datetime.now(timezone.utc)-timedelta(days=7)))
                products = ProductService(engine, actor)
                product = products.create_product(ProductDraft("女士包", target_market="美国"))
                products.save_analysis(product.id, 1, {key: "模拟分析" for key in ANALYSIS_FIELDS})
                personas = PersonaService(engine, actor)
                persona_id = personas.save_analysis(product.id, 1, {g: {key: "模拟画像" for key in keys} for g, keys in PERSONA_FIELDS.items()}, "mock")
                personas.link_customer(persona_id, new.id)
                strategy_id = AdStrategyService(engine, actor).save_plan(product.id, 1, INPUTS, RESULT, "mock", str(uuid4()))
                ads = AdPerformanceService(engine, actor)
                ads.create_record(PerformanceDraft("测试广告", date.today()-timedelta(days=1), "US", product.id,
                    Decimal(100), 1000, 100, 10, 2, Decimal(300)))
                growth = GrowthDashboardService(engine, actor)
                snapshot = growth.snapshot(); claim = growth.claim(snapshot, "mock")
                growth.finish(*claim, {field: "模拟日报" for field in FIELDS})
                ops = OperationsService(engine, actor)
                snapshot = ops.snapshot(); op_claim = ops.claim(snapshot, "mock")
                self.assertEqual(snapshot["followups"][0]["id"], new.id)
                ops.finish(*op_claim, plan_for(snapshot))
            finally:
                engine.dispose()
            for _ in range(2):
                engine = initialize_database(path)
                try:
                    self.assertEqual(CustomerService(engine, actor).get_customer(1), original)
                    self.assertTrue(ProductService(engine, actor).get_product(product.id).analysis_json)
                    self.assertEqual(PersonaService(engine, actor).list_history(customer_id=new.id)[0]["id"], persona_id)
                    self.assertEqual(AdStrategyService(engine, actor).get_plan(strategy_id)["result"], RESULT)
                    self.assertEqual(AdPerformanceService(engine, actor).ranking(date.today()-timedelta(days=7), date.today(), "USD")[0]["metrics"]["ROI"], 200)
                    self.assertEqual(GrowthDashboardService(engine, actor).get_report(claim[0])["status"], "complete")
                    self.assertEqual(OperationsService(engine, actor).get_report(op_claim[0])["status"], "complete")
                    with engine.connect() as connection:
                        self.assertEqual(connection.execute(text("PRAGMA integrity_check")).scalar(), "ok")
                        self.assertEqual(connection.execute(text("PRAGMA foreign_key_check")).all(), [])
                        self.assertEqual([tuple(r) for r in connection.execute(text("SELECT * FROM users"))], users_before)
                        self.assertEqual(tuple(connection.execute(text("SELECT * FROM customers WHERE id=1")).one())[:13], customers_before[0])
                finally:
                    engine.dispose()
