from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
from sqlalchemy import inspect, text, create_engine, URL
from customer_test_support import CustomerTestCase
from ai_test_support import response_body, write_config
from database.db import initialize_database, session_scope
from database.models import User, Customer
from database.product_models import Product
from domain.products import ProductDraft, ANALYSIS_FIELDS, validate_product_analysis
from domain.ai_analysis import AIError
from domain.customers import CustomerDraft
from services.product_service import ProductService, ProductError
from services.product_ai_service import ProductAIService

RESULT = {key: "建议测试：" + key for key in ANALYSIS_FIELDS}

class ProductTests(CustomerTestCase):
    def setUp(self):
        super().setUp()
        self.products = ProductService(self.engine, self.sales)
        self.admin_products = ProductService(self.engine, self.admin)
        self.other_products = ProductService(self.engine, self.other)

    def test_all_fields_precision_and_persistence(self):
        draft = ProductDraft("女士包", "箱包", "USD 20–30", Decimal("10.15"), "美国", "可调肩带", "C端零售客户", "handbag", "C:/图片/bag.png", "无品牌")
        product = self.products.create_product(draft)
        self.assertEqual(product.cost, Decimal("10.15"))
        for key in draft.__dataclass_fields__:
            self.assertEqual(getattr(product, key), getattr(draft, key))
        with session_scope(self.engine) as session:
            self.assertEqual(session.get(Product, product.id).cost, 1015)
        engine = initialize_database(self.path)
        try:
            self.assertEqual(ProductService(engine, self.sales).get_product(product.id), product)
        finally:
            engine.dispose()

    def test_permissions_for_every_operation(self):
        product = self.products.create_product(ProductDraft("Private"))
        self.assertEqual(self.other_products.list_products(), [])
        self.assertEqual(len(self.admin_products.list_products()), 1)
        for action in (lambda: self.other_products.get_product(product.id), lambda: self.other_products.update_product(product.id, 1, ProductDraft("Attack")), lambda: self.other_products.delete_product(product.id), lambda: self.other_products.save_analysis(product.id, 1, RESULT)):
            with self.assertRaises(ProductError): action()
        self.admin_products.update_product(product.id, 1, ProductDraft("Admin edit"))
        self.assertEqual(self.products.get_product(product.id).name, "Admin edit")

    def test_validation_and_unknown_cost(self):
        for changes in ({"name": " "}, {"cost": "NaN"}, {"cost": "-1"}, {"cost": "1.001"}, {"cost": "1000000000"}, {"customer_type": "bad"}, {"features": "x"*4001}):
            with self.assertRaises(ProductError):
                self.products.create_product(replace(ProductDraft("Bag"), **changes))
        self.assertIsNone(self.products.create_product(ProductDraft("unknown")).cost)
        self.assertEqual(self.products.create_product(ProductDraft("zero", cost=Decimal(0))).cost, 0)

    def test_analysis_save_invalidate_and_stale_update(self):
        product = self.products.create_product(ProductDraft("Bag"))
        self.products.save_analysis(product.id, 1, RESULT)
        saved = self.products.get_product(product.id)
        self.assertEqual(json.loads(saved.analysis_json), RESULT)
        self.assertIsNotNone(saved.analyzed_time)
        self.products.update_product(product.id, 1, ProductDraft("New Bag"))
        self.assertIsNone(self.products.get_product(product.id).analysis_json)
        with self.assertRaises(ProductError): self.products.save_analysis(product.id, 1, RESULT)
        with self.assertRaises(ProductError): self.products.update_product(product.id, 1, ProductDraft("stale"))
        self.products.delete_product(product.id)
        with self.assertRaises(ProductError): self.products.save_analysis(product.id, 2, RESULT)

    def test_invalid_session(self):
        with session_scope(self.engine) as session:
            session.delete(session.get(User, self.other.id))
        with self.assertRaises(ProductError): self.other_products.list_products()
        with self.assertRaises(ProductError): self.other_products.create_product(ProductDraft("denied"))

    def test_ai_payload_and_strict_results(self):
        config = Path(self.temp.name) / "ai.ini"
        write_config(config, response_format="json_object")
        service = ProductAIService(config)
        payload = json.loads(service.prepare_request(ProductDraft("女士包", image_path="C:/private/name/bag.png")).body)
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertNotIn("private", payload["messages"][1]["content"])
        self.assertEqual(service.parse_response(200, response_body(RESULT)), RESULT)
        for content in ('{}', '[]', json.dumps({**RESULT, "extra": "x"}), json.dumps({**RESULT, "客户画像": ""}), '{"客户画像":"a","客户画像":"b"}'):
            with self.assertRaises(AIError): validate_product_analysis(content)
        with self.assertRaises(AIError): service.parse_response(401, b"secret")

    def test_upgrade_phase6_adds_only_product_table(self):
        path = self.path.parent / "legacy.db"
        old = create_engine(URL.create("sqlite", database=str(path)))
        User.__table__.create(old)
        Customer.__table__.create(old)
        with old.begin() as conn:
            conn.execute(text("INSERT INTO users(id,username,password,role,created_time) VALUES(1,'legacy','saved-hash','admin','2025-01-01')"))
        from services.customer_service import CustomerService
        actor = replace(self.admin, id=1)
        original = CustomerService(old, actor).create_customer(CustomerDraft("Legacy", notes="keep"))
        before_columns = inspect(old).get_columns("customers")
        old.dispose()
        for _ in range(2):
            upgraded = initialize_database(path)
            try:
                self.assertEqual(set(inspect(upgraded).get_table_names()), {"users", "customers", "products", "persona_analyses", "persona_customers", "ad_strategy_plans", "ad_performance_records", "growth_daily_reports", "operations_daily_plans"})
                self.assertEqual([c["name"] for c in inspect(upgraded).get_columns("customers")], [c["name"] for c in before_columns])
                self.assertEqual(CustomerService(upgraded, actor).get_customer(original.id), original)
                with upgraded.connect() as conn:
                    self.assertEqual(conn.scalar(text("SELECT password FROM users WHERE id=1")), "saved-hash")
            finally:
                upgraded.dispose()
