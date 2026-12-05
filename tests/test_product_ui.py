import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import json
import time
from pathlib import Path
from unittest.mock import patch
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtNetwork import QNetworkProxy
from PyQt6.QtTest import QTest
from customer_test_support import CustomerTestCase
from ai_test_support import LocalAIEndpoint, response_body, write_config
from test_products import RESULT
from domain.products import ProductDraft
from services.product_service import ProductService
from services.product_ai_service import ProductAIService
from controllers.product_controller import ProductController, ProductAnalysisController
from ui.products import ProductListView, ProductDialog, ProductAnalysisDialog

class ProductUITests(CustomerTestCase):
    def test_empty_product_guidance_and_creation_refresh_dependents(self):
        from ui.personas import PersonaView
        from ui.ad_strategy import AdStrategyView
        from ui.ad_performance import AdPerformanceDialog
        from controllers.persona_controller import PersonaController
        from controllers.ad_strategy_controller import AdStrategyController
        from services.persona_service import PersonaService
        from services.ad_strategy_service import AdStrategyService
        self.products.delete_product(self.product.id)
        view = ProductListView(); personas = PersonaView(); strategy = AdStrategyView()
        for widget in (view, personas, strategy): self.addCleanup(widget.close)
        controller = ProductController(self.products, self.ai, view)
        persona = PersonaController(PersonaService(self.engine,self.sales), self.products, self.sales_service, self.ai, personas)
        advisor = AdStrategyController(AdStrategyService(self.engine,self.sales), self.products, self.ai, strategy)
        controller.products_changed.connect(persona.refresh)
        controller.products_changed.connect(advisor.on_show)
        strategy.product_create_requested.connect(controller.add)
        self.assertFalse(view.empty_hint.isHidden())
        self.assertFalse(strategy.add_product.isHidden())
        self.assertFalse(personas.add_product.isHidden())
        def fill(dialog):
            dialog.inputs['name'].setText('First product')
            dialog.submit()
            return 0
        with patch.object(ProductDialog, 'exec', fill): strategy.add_product.click()
        product = self.products.list_products()[0]
        self.assertGreater(strategy.products.findData(product.id), 0)
        self.assertGreater(personas.products.findData(product.id), 0)
        self.assertTrue(view.empty_hint.isHidden())
        self.assertTrue(strategy.add_product.isHidden())
        self.assertTrue(personas.add_product.isHidden())
        ad = AdPerformanceDialog(self.products.list_products()); self.addCleanup(ad.close)
        self.assertGreater(ad.product.findData(product.id), 0)
        view.table.selectRow(0)
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes): controller.delete()
        self.assertEqual(strategy.products.count(), 1)
        self.assertFalse(strategy.add_product.isHidden())
        self.assertFalse(personas.add_product.isHidden())

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        self.products = ProductService(self.engine, self.sales)
        self.product = self.products.create_product(ProductDraft("女士包", features="可调肩带"))
        self.endpoint = LocalAIEndpoint()
        self.addCleanup(self.endpoint.close)
        config = Path(self.temp.name) / "config.ini"
        write_config(config, base_url=self.endpoint.base_url, timeout_seconds="1")
        self.ai = ProductAIService(config)
        self.view = ProductAnalysisDialog(self.product, config)
        self.addCleanup(self.view.close)
        self.controller = ProductAnalysisController(self.products, self.ai, self.product, self.view)
        self.controller.client.manager.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))

    def wait(self):
        deadline = time.monotonic()+3
        while self.controller.client.running and time.monotonic()<deadline: QTest.qWait(10)
        self.assertFalse(self.controller.client.running)
        self.assertTrue(self.view.start_button.isEnabled())

    def test_ai_generate_save_reopen_copy(self):
        self.endpoint.enqueue(body=response_body(RESULT))
        self.view.start_button.click()
        self.wait()
        product = self.products.get_product(self.product.id)
        self.assertEqual(json.loads(product.analysis_json), RESULT)
        reopened = ProductAnalysisDialog(product, self.ai.config_path)
        self.addCleanup(reopened.close)
        self.assertIn("推荐广告形式", reopened.result.toPlainText())
        reopened.copy_button.click()
        self.assertEqual(self.app.clipboard().text(), reopened.result.toPlainText())

    def test_edit_while_request_running_does_not_save_stale_result(self):
        self.endpoint.enqueue(body=response_body(RESULT), delay=0.1)
        self.view.start_button.click()
        self.products.update_product(self.product.id, 1, ProductDraft("changed"))
        self.wait()
        self.assertIsNone(self.products.get_product(self.product.id).analysis_json)
        self.assertIn("未保存", self.view.message.text())
        self.assertEqual(self.view.result.toPlainText(), "")

    def test_cancel_timeout_errors_and_retry(self):
        self.endpoint.enqueue(body=response_body(RESULT), delay=1.2)
        self.view.start_button.click()
        self.wait()
        self.assertIn("超时", self.view.message.text())
        self.endpoint.enqueue(status=401, body=b"secret")
        self.view.start_button.click()
        self.wait()
        self.assertNotIn("secret", self.view.message.text())
        self.assertIn("拒绝", self.view.message.text())
        self.endpoint.enqueue(body=response_body(RESULT), delay=0.2)
        self.view.start_button.click()
        QTest.qWait(30)
        self.view.cancel_button.click()
        self.wait()
        self.assertIsNone(self.products.get_product(self.product.id).analysis_json)
        self.endpoint.enqueue(body=response_body(RESULT))
        self.view.start_button.click()
        self.wait()
        self.assertIsNotNone(self.products.get_product(self.product.id).analysis_json)

    def test_form_and_controller_crud(self):
        view = ProductListView()
        self.addCleanup(view.close)
        controller = ProductController(self.products, self.ai, view)
        def fill(dialog):
            dialog.inputs["name"].setText("New product")
            dialog.cost.setText("12.34")
            dialog.submit()
            return 0
        with patch.object(ProductDialog, "exec", fill): view.add_requested.emit()
        self.assertEqual(view.table.rowCount(), 2)
        view.table.selectRow(0)
        with patch.object(ProductDialog, "exec", fill): view.edit_requested.emit()
        product = self.products.get_product(view.selected_id())
        self.assertEqual(product.revision, 2)
        self.assertEqual(str(product.cost), "12.34")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No): view.delete_requested.emit()
        self.assertEqual(view.table.rowCount(), 2)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes): view.delete_requested.emit()
        self.assertEqual(view.table.rowCount(), 1)

    def test_missing_key_and_deleted_product(self):
        write_config(self.ai.config_path, api_key="")
        self.view.start_button.click()
        self.assertIn("API KEY", self.view.message.text())
        self.products.delete_product(self.product.id)
        self.view.start_button.click()
        self.assertIn("不存在", self.view.message.text())
