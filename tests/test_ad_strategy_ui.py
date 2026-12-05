import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import time
from pathlib import Path
from copy import deepcopy
from PyQt6.QtWidgets import QApplication
from PyQt6.QtNetwork import QNetworkProxy
from PyQt6.QtTest import QTest
from customer_test_support import CustomerTestCase
from ai_test_support import LocalAIEndpoint,response_body,write_config
from test_ad_strategy import RESULT
from domain.products import ProductDraft
from services.product_service import ProductService
from services.ad_strategy_service import AdStrategyService
from services.ad_strategy_ai_service import AdStrategyAIService
from controllers.ad_strategy_controller import AdStrategyController
from ui.ad_strategy import AdStrategyView

class StrategyUITests(CustomerTestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        self.products=ProductService(self.engine,self.sales)
        self.product=self.products.create_product(ProductDraft("女士包"))
        self.service=AdStrategyService(self.engine,self.sales)
        self.endpoint=LocalAIEndpoint();self.addCleanup(self.endpoint.close)
        config=Path(self.temp.name)/"ai.ini";write_config(config,base_url=self.endpoint.base_url,timeout_seconds="1")
        self.ai=AdStrategyAIService(config);self.view=AdStrategyView()
        self.controller=AdStrategyController(self.service,self.products,self.ai,self.view)
        self.controller.client.manager.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self.addCleanup(self.view.close);self.addCleanup(self.controller.client.cancel)
        self.view.products.setCurrentIndex(self.view.products.findData(self.product.id))
        self.view.market.setText("美国");self.view.budget.setText("100")

    def wait(self):
        end=time.monotonic()+3
        while self.controller.client.running and time.monotonic()<end:QTest.qWait(10)
        self.assertFalse(self.controller.client.running);self.assertTrue(self.view.generate.isEnabled())

    def generate(self):
        self.endpoint.enqueue(body=response_body(RESULT));self.view.generate.click();self.wait()

    def test_generate_explicit_save_copy_and_history(self):
        self.generate()
        self.assertEqual(self.service.list_plans(),[])
        self.assertTrue(self.view.save.isEnabled())
        self.controller.on_show()
        self.assertTrue(self.view.save.isEnabled())
        self.view.copy.click();self.assertIn("视频70%",self.app.clipboard().text())
        self.view.save.click();self.view.save.click()
        self.assertEqual(len(self.service.list_plans()),1)
        self.view.refresh.click();self.view.history.selectRow(0)
        self.assertIn("USD 100.00",self.view.report.toPlainText())
        self.assertFalse(self.view.save.isEnabled())

    def test_input_change_invalidates_unsaved_report(self):
        self.generate();self.view.budget.setText("50")
        self.assertFalse(self.view.save.isEnabled());self.assertEqual(self.view.report.toPlainText(),"")
        self.generate()
        self.assertIn("预算",self.view.message.text())
        self.assertFalse(self.view.save.isEnabled());self.assertEqual(self.service.list_plans(),[])

    def test_product_changes_during_request_or_before_save(self):
        self.endpoint.enqueue(body=response_body(RESULT),delay=.1);self.view.generate.click()
        self.products.update_product(self.product.id,1,ProductDraft("changed"));self.wait()
        self.assertFalse(self.view.save.isEnabled())
        self.generate();self.products.delete_product(self.product.id);self.view.save.click()
        self.assertEqual(self.service.list_plans(),[]);self.assertIn("不存在",self.view.message.text())

    def test_timeout_cancel_error_retry(self):
        self.endpoint.enqueue(body=response_body(RESULT),delay=1.2);self.view.generate.click();self.wait()
        self.assertIn("超时",self.view.message.text())
        self.endpoint.enqueue(status=401,body=b"secret");self.view.generate.click();self.wait()
        self.assertNotIn("secret",self.view.message.text())
        self.endpoint.enqueue(body=response_body(RESULT),delay=.2);self.view.generate.click();QTest.qWait(30);self.view.cancel.click();self.wait()
        self.assertEqual(self.service.list_plans(),[]);self.assertFalse(self.view.save.isEnabled())
        self.generate();self.assertTrue(self.view.save.isEnabled())

    def test_empty_inputs_and_missing_key(self):
        self.view.market.clear();self.view.generate.click();self.assertIn("目标市场",self.view.message.text())
        self.view.market.setText("美国");write_config(self.ai.config_path,api_key="")
        self.view.generate.click();self.assertIn("API KEY",self.view.message.text())
