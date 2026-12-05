from dataclasses import replace
import json
from pathlib import Path
from sqlalchemy import inspect, select
from customer_test_support import CustomerTestCase
from ai_test_support import write_config, response_body
from database.db import initialize_database, session_scope
from database.persona_models import PersonaAnalysis, PersonaCustomer
from domain.personas import PERSONA_FIELDS, validate_persona
from domain.products import ProductDraft
from domain.customers import CustomerDraft
from domain.ai_analysis import AIError
from services.persona_service import PersonaService, PersonaError
from services.persona_ai_service import PersonaAIService
from services.product_service import ProductService

RESULT = {group: {field: "待测试建议："+field for field in fields} for group, fields in PERSONA_FIELDS.items()}

class PersonaTests(CustomerTestCase):
    def setUp(self):
        super().setUp()
        self.products = ProductService(self.engine, self.sales)
        self.personas = PersonaService(self.engine, self.sales)
        self.other_personas = PersonaService(self.engine, self.other)
        self.admin_personas = PersonaService(self.engine, self.admin)
        self.product = self.products.create_product(ProductDraft("女士包", features="可调肩带"))
        self.customer = self.sales_service.create_customer(CustomerDraft("Alice"))

    def save(self):
        return self.personas.save_analysis(self.product.id, self.product.revision, RESULT, "test-model")

    def test_history_appends_and_survives_restart(self):
        first, second = self.save(), self.save()
        self.assertNotEqual(first, second)
        rows = self.personas.list_history(self.product.id)
        self.assertEqual([r["id"] for r in rows], [second, first])
        self.assertEqual(rows[0]["result"], RESULT)
        self.assertEqual(rows[0]["product_snapshot"]["name"], "女士包")
        self.assertEqual(rows[0]["schema_version"], 1)
        engine = initialize_database(self.path)
        try:
            self.assertEqual(PersonaService(engine, self.sales).get_analysis(first)["result"], RESULT)
        finally: engine.dispose()

    def test_revision_snapshot_survives_edit_and_delete(self):
        first = self.save()
        self.products.update_product(self.product.id, 1, ProductDraft("new name"))
        with self.assertRaises(PersonaError): self.save()
        second = self.personas.save_analysis(self.product.id, 2, RESULT, "new-model")
        self.assertEqual(self.personas.get_analysis(first)["product_snapshot"]["name"], "女士包")
        self.assertEqual(self.personas.get_analysis(second)["product_revision"], 2)
        self.products.delete_product(self.product.id)
        self.assertEqual(len(self.personas.list_history()), 2)
        self.assertIsNone(self.personas.get_analysis(first)["product_id"])
        with self.assertRaises(PersonaError): self.save()

    def test_crm_link_idempotency_unlink_and_customer_delete(self):
        history = self.save()
        self.personas.link_customer(history, self.customer.id)
        self.personas.link_customer(history, self.customer.id)
        self.assertEqual(len(self.personas.linked_customers(history)), 1)
        self.assertEqual(self.personas.list_history(customer_id=self.customer.id)[0]["id"], history)
        self.assertEqual(self.sales_service.get_customer(self.customer.id), self.customer)
        self.personas.unlink_customer(history, self.customer.id)
        self.assertEqual(self.personas.list_history(customer_id=self.customer.id), [])
        self.personas.link_customer(history, self.customer.id)
        self.sales_service.delete_customer(self.customer.id)
        self.assertEqual(self.personas.linked_customers(history), [])
        self.assertEqual(self.personas.get_analysis(history)["result"], RESULT)

    def test_permissions_all_entry_points_and_forged_role(self):
        history = self.save()
        outsider = self.other_service.create_customer(CustomerDraft("Other"))
        for action in (lambda: self.other_personas.get_analysis(history), lambda: self.other_personas.linked_customers(history), lambda: self.other_personas.link_customer(history, outsider.id), lambda: self.other_personas.unlink_customer(history, self.customer.id), lambda: self.other_personas.save_analysis(self.product.id, 1, RESULT, "model"), lambda: self.personas.link_customer(history, outsider.id), lambda: self.other_personas.list_history(customer_id=self.customer.id)):
            with self.assertRaises(PersonaError): action()
        self.assertEqual(self.other_personas.list_history(), [])
        forged = PersonaService(self.engine, replace(self.other, role="admin"))
        with self.assertRaises(PersonaError): forged.get_analysis(history)
        self.assertEqual(len(self.admin_personas.list_history()), 1)

    def test_admin_generation_retains_product_ownership_and_link_scope(self):
        history = self.admin_personas.save_analysis(self.product.id, 1, RESULT, "model")
        self.assertEqual(self.personas.get_analysis(history)["owner_id"], self.sales.id)
        outsider = self.other_service.create_customer(CustomerDraft("private"))
        self.admin_personas.link_customer(history, outsider.id)
        self.assertEqual(self.personas.linked_customers(history), [])
        self.assertEqual(len(self.admin_personas.linked_customers(history)), 1)
        with self.assertRaises(PersonaError): self.personas.unlink_customer(history, outsider.id)

    def test_nested_json_validation_and_failed_save_rollback(self):
        for bad in ({}, {**RESULT, "extra": {}}, {**RESULT, "C端画像": {}}, {**RESULT, "B端画像": {**RESULT["B端画像"], "行业": []}}, {**RESULT, "B端画像": {**RESULT["B端画像"], "行业": " "}}):
            with self.assertRaises(AIError): self.personas.save_analysis(self.product.id, 1, bad, "model")
        with self.assertRaises(AIError): validate_persona('{"C端画像":{},"C端画像":{}}')
        with self.assertRaises(PersonaError): self.personas.save_analysis(self.product.id, 1, RESULT, "")
        self.assertEqual(self.personas.list_history(), [])

    def test_ai_payload_does_not_send_customer_data_cost_or_paths(self):
        config = Path(self.temp.name)/"ai.ini"
        write_config(config, response_format="json_object")
        ai = PersonaAIService(config)
        payload = json.loads(ai.prepare_request(ProductDraft("Bag", cost=123, notes="private-note", image_path="secret/path")).body)
        data = json.loads(payload["messages"][1]["content"])
        self.assertNotIn("备注", data)
        self.assertNotIn("产品图片路径", data)
        self.assertNotIn("成本", str(data))
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertEqual(ai.parse_response(200, response_body(RESULT)), RESULT)
        write_config(config)
        payload = json.loads(ai.prepare_request(self.product).body)
        self.assertEqual(set(payload["response_format"]["json_schema"]["schema"]["properties"]), set(PERSONA_FIELDS))

    def test_upgrade_old_product_database_is_additive(self):
        before = self.products.get_product(self.product.id)
        PersonaCustomer.__table__.drop(self.engine)
        PersonaAnalysis.__table__.drop(self.engine)
        for _ in range(2):
            engine = initialize_database(self.path)
            try:
                self.assertIn("persona_analyses", inspect(engine).get_table_names())
                self.assertEqual(ProductService(engine, self.sales).get_product(self.product.id), before)
            finally: engine.dispose()
        self.assertEqual(self.sales_service.get_customer(self.customer.id), self.customer)
