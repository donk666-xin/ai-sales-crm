import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from PyQt6.QtWidgets import QApplication
from PyQt6.QtNetwork import QNetworkProxy
from PyQt6.QtTest import QTest
from customer_test_support import CustomerTestCase
from ai_test_support import LocalAIEndpoint,response_body,write_config
from test_growth_dashboard import REPORT
from services.growth_dashboard_service import GrowthDashboardService
from services.growth_report_ai_service import GrowthReportAIService
from controllers.growth_dashboard_controller import GrowthDashboardController
from ui.growth_dashboard import GrowthDashboardView
class GrowthUITests(CustomerTestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        super().setUp();self.endpoint=LocalAIEndpoint();self.addCleanup(self.endpoint.close)
        config=Path(self.temp.name)/"ai.ini";write_config(config,base_url=self.endpoint.base_url,timeout_seconds="1")
        self.ai=GrowthReportAIService(config);self.service=GrowthDashboardService(self.engine,self.sales);self.view=GrowthDashboardView()
        self.controller=GrowthDashboardController(self.service,self.ai,self.view)
        self.controller.timer.stop();self.controller.start_timer.stop()
        self.controller.client.manager.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self.addCleanup(self.view.close);self.addCleanup(self.controller.shutdown)
    def wait(self):
        end=time.monotonic()+3
        while self.controller.client.running and time.monotonic()<end:QTest.qWait(10)
        self.assertFalse(self.controller.client.running)
    def test_generate_save_history_and_copy_without_duplicate_request(self):
        self.endpoint.enqueue(body=response_body(REPORT));self.view.generate.click();self.wait()
        rows=self.service.list_reports();self.assertEqual(rows[0]["status"],"complete")
        self.assertIn("明日行动计划",self.view.report.toPlainText())
        self.view.copy.click();self.assertEqual(self.app.clipboard().text(),self.view.report.toPlainText())
        self.view.generate.click();self.assertFalse(self.controller.client.running)
        self.assertEqual(self.endpoint.requests.qsize(),1)
        self.assertEqual(len(self.service.list_reports()),1)
    def test_auto_time_and_opt_out(self):
        self.controller.hour=18
        with patch("controllers.growth_dashboard_controller.datetime") as clock:
            clock.now.return_value=datetime(2026,9,28,17);self.controller.tick();self.assertFalse(self.controller.client.running)
            clock.now.return_value=datetime(2026,9,28,18);self.view.auto.setChecked(False);self.controller.tick();self.assertFalse(self.controller.client.running)
            self.view.auto.setChecked(True);self.endpoint.enqueue(body=response_body(REPORT));self.controller.tick();self.wait()
        self.assertEqual(len(self.service.list_reports()),1)
    def test_timeout_not_retried_automatically_manual_retry_works(self):
        self.endpoint.enqueue(body=response_body(REPORT),delay=1.2);self.view.generate.click();self.wait()
        self.assertEqual(self.service.list_reports()[0]["status"],"failed")
        self.controller.generate(False);self.assertFalse(self.controller.client.running)
        self.endpoint.enqueue(body=response_body(REPORT));self.view.generate.click();self.wait()
        self.assertEqual(self.service.list_reports()[0]["status"],"complete")
    def test_cancel_and_missing_key(self):
        write_config(self.ai.config_path,api_key="");self.view.generate.click()
        self.assertEqual(self.service.list_reports(),[]);self.assertIn("API KEY",self.view.message.text())
        write_config(self.ai.config_path,base_url=self.endpoint.base_url)
        self.endpoint.enqueue(body=response_body(REPORT),delay=.2);self.view.generate.click();QTest.qWait(30);self.view.cancel.click();self.wait()
        self.assertEqual(self.service.list_reports()[0]["status"],"failed")
    def test_switch_currency_separate_report_and_no_stale_history(self):
        self.endpoint.enqueue(body=response_body(REPORT));self.view.generate.click();self.wait()
        self.view.currency.setCurrentText("EUR");self.endpoint.enqueue(body=response_body(REPORT));self.view.generate.click();self.wait()
        self.assertEqual({r["currency"] for r in self.service.list_reports()},{"USD","EUR"})
        self.service.actor=self.other;self.controller.refresh()
        self.assertEqual(self.view.report.toPlainText(),"")
        self.assertEqual(self.view.history.count(),1)
