import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import json
from pathlib import Path
import time
from PyQt6.QtWidgets import QApplication
from PyQt6.QtNetwork import QNetworkProxy
from PyQt6.QtTest import QTest
from customer_test_support import CustomerTestCase
from ai_test_support import LocalAIEndpoint, response_body, write_config
from test_personas import RESULT
from domain.products import ProductDraft
from domain.customers import CustomerDraft
from services.product_service import ProductService
from services.persona_service import PersonaService
from services.persona_ai_service import PersonaAIService
from controllers.persona_controller import PersonaController
from ui.personas import PersonaView

class PersonaUITests(CustomerTestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        self.products = ProductService(self.engine, self.sales)
        self.product = self.products.create_product(ProductDraft("女士包"))
        self.personas = PersonaService(self.engine, self.sales)
        self.customer = self.sales_service.create_customer(CustomerDraft("Alice"))
        self.endpoint = LocalAIEndpoint()
        self.addCleanup(self.endpoint.close)
        config = Path(self.temp.name)/"ai.ini"
        write_config(config, base_url=self.endpoint.base_url, timeout_seconds="1")
        self.ai = PersonaAIService(config)
        self.view = PersonaView()
        self.controller = PersonaController(self.personas, self.products, self.sales_service, self.ai, self.view)
        self.controller.client.manager.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self.addCleanup(self.view.close)
        self.addCleanup(self.controller.client.cancel)
        self.view.products.setCurrentIndex(self.view.products.findData(self.product.id))

    def wait(self):
        deadline = time.monotonic()+3
        while self.controller.client.running and time.monotonic()<deadline: QTest.qWait(10)
        self.assertFalse(self.controller.client.running)
        self.assertTrue(self.view.generate.isEnabled())

    def generate(self):
        self.endpoint.enqueue(body=response_body(RESULT))
        self.view.generate.click()
        self.wait()

    def test_full_generate_history_link_filter_unlink_and_copy(self):
        self.generate()
        self.assertEqual(json.loads(self.view.result.toPlainText()), RESULT)
        first = self.view.selected_id()
        self.view.customer_choice.setCurrentIndex(self.view.customer_choice.findData(self.customer.id))
        self.view.add_link.click()
        self.assertEqual(self.view.linked.count(), 1)
        self.view.copy.click()
        self.assertEqual(json.loads(self.app.clipboard().text()), RESULT)
        self.generate()
        self.assertEqual(self.view.history.rowCount(), 2)
        self.view.customer_filter.setCurrentIndex(self.view.customer_filter.findData(self.customer.id))
        self.assertEqual(self.view.history.rowCount(), 1)
        self.view.history.selectRow(0)
        self.assertEqual(self.view.selected_id(), first)
        self.view.linked.setCurrentRow(0)
        self.view.remove_link.click()
        self.assertEqual(self.view.history.rowCount(), 0)
        self.assertEqual(self.view.result.toPlainText(), "")
        self.assertEqual(self.sales_service.get_customer(self.customer.id), self.customer)

    def test_stale_and_deleted_products_do_not_save(self):
        self.endpoint.enqueue(body=response_body(RESULT), delay=.15)
        self.view.generate.click()
        self.products.update_product(self.product.id, 1, ProductDraft("Updated"))
        self.wait()
        self.assertIn("已修改", self.view.message.text())
        self.assertEqual(self.personas.list_history(), [])
        self.endpoint.enqueue(body=response_body(RESULT), delay=.15)
        self.view.generate.click()
        self.products.delete_product(self.product.id)
        self.wait()
        self.assertEqual(self.personas.list_history(), [])

    def test_cancel_timeout_invalid_response_and_retry(self):
        self.endpoint.enqueue(body=response_body(RESULT), delay=1.2)
        self.view.generate.click()
        self.wait()
        self.assertIn("超时", self.view.message.text())
        self.endpoint.enqueue(body=response_body({}))
        self.view.generate.click()
        self.wait()
        self.assertIn("格式", self.view.message.text())
        self.endpoint.enqueue(body=response_body(RESULT), delay=.2)
        self.view.generate.click()
        QTest.qWait(30)
        self.view.cancel.click()
        self.wait()
        self.assertEqual(self.personas.list_history(), [])
        self.generate()
        self.assertEqual(len(self.personas.list_history()), 1)

    def test_view_saved_history_after_product_deletion(self):
        self.generate()
        self.products.delete_product(self.product.id)
        self.view.refresh.click()
        self.assertIsNone(self.view.products.currentData())
        self.assertEqual(self.view.history.rowCount(), 1)
        self.view.history.selectRow(0)
        self.assertEqual(json.loads(self.view.snapshot.toPlainText())["name"], "女士包")
        self.assertIn("已删除", self.view.history.item(0,1).text())
        self.view.generate.click()
        self.assertIn("选择具体产品", self.view.message.text())

    def test_missing_key_and_denied_history_clear_detail(self):
        self.generate()
        write_config(self.ai.config_path, api_key="")
        self.view.generate.click()
        self.assertIn("API KEY", self.view.message.text())
        from services.auth_service import UserInfo
        self.personas.actor = self.other
        self.controller.reload_history()
        self.assertEqual(self.view.history.rowCount(), 0)
        self.assertEqual(self.view.result.toPlainText(), "")
