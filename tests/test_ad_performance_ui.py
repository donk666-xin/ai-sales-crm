import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
import json,time
from unittest.mock import patch
from PyQt6.QtWidgets import QApplication,QMessageBox
from PyQt6.QtNetwork import QNetworkProxy
from PyQt6.QtTest import QTest
from customer_test_support import CustomerTestCase
from ai_test_support import LocalAIEndpoint,response_body,write_config
from test_ad_performance import RESULT
from domain.products import ProductDraft
from domain.ad_performance import PerformanceDraft
from services.product_service import ProductService
from services.ad_performance_service import AdPerformanceService
from services.ad_performance_ai_service import AdPerformanceAIService
from controllers.ad_performance_controller import AdPerformanceController,AdRankingController,AdPerformanceAnalysisController
from ui.ad_performance import AdPerformanceView,AdPerformanceDialog,AdPerformanceAnalysisDialog

class PerformanceUITests(CustomerTestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        super().setUp();self.products=ProductService(self.engine,self.sales)
        self.product=self.products.create_product(ProductDraft("Bag"));self.ads=AdPerformanceService(self.engine,self.sales)
        self.draft=PerformanceDraft("Video",date.today(),"美国",self.product.id,Decimal(100),1000,100,10,2,Decimal(200))
        self.endpoint=LocalAIEndpoint();self.addCleanup(self.endpoint.close)
        config=Path(self.temp.name)/"ai.ini";write_config(config,base_url=self.endpoint.base_url,timeout_seconds="1")
        self.ai=AdPerformanceAIService(config)
    def analysis(self):
        self.row=self.ads.create_record(self.draft);self.view=AdPerformanceAnalysisDialog(self.row)
        self.controller=AdPerformanceAnalysisController(self.ads,self.ai,self.row,self.view)
        self.controller.client.manager.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self.addCleanup(self.view.close);self.addCleanup(self.controller.client.cancel)
    def wait(self):
        deadline=time.monotonic()+3
        while self.controller.client.running and time.monotonic()<deadline:QTest.qWait(10)
        self.assertFalse(self.controller.client.running);self.assertTrue(self.view.start.isEnabled())
    def test_crud_updates_dashboard_ranking(self):
        view=AdPerformanceView();ranking=AdPerformanceView(ranking=True)
        self.addCleanup(view.close);self.addCleanup(ranking.close)
        controller=AdPerformanceController(self.ads,self.products,self.ai,view);rank_controller=AdRankingController(self.ads,ranking)
        self.addCleanup(rank_controller.timer.stop);controller.changed.connect(rank_controller.refresh)
        def fill(dialog):
            dialog.name.setText("Video");dialog.country.setText("美国");dialog.product.setCurrentIndex(dialog.product.findData(self.product.id));dialog.spend.setText("100")
            dialog.counts["impressions"].setValue(1000);dialog.counts["clicks"].setValue(100);dialog.counts["inquiries"].setValue(10);dialog.counts["deals"].setValue(2);dialog.revenue.setText("200");dialog.submit();return 0
        with patch.object(AdPerformanceDialog,"exec",fill):view.add_requested.emit()
        self.assertEqual(view.table.rowCount(),1);self.assertEqual(ranking.table.rowCount(),1)
        self.assertEqual(ranking.table.item(0,15).text(),"100.00%")
        view.table.selectRow(0)
        with patch.object(AdPerformanceDialog,"exec",fill):view.edit_requested.emit()
        view.table.selectRow(0)
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes):view.delete_requested.emit()
        self.assertEqual(ranking.table.rowCount(),0)
    def test_ai_success_and_reopen(self):
        self.analysis();self.endpoint.enqueue(body=response_body(RESULT));self.view.start.click();self.wait()
        row=self.ads.get_record(self.row["id"]);self.assertEqual(json.loads(row["analysis_json"]),RESULT)
        dialog=AdPerformanceAnalysisDialog(row);self.addCleanup(dialog.close);self.assertIn("优化建议",dialog.result.toPlainText())
    def test_stale_request_never_writes(self):
        self.analysis();self.endpoint.enqueue(body=response_body(RESULT),delay=.1);self.view.start.click()
        self.ads.update_record(self.row["id"],1,replace(self.draft,clicks=90));self.wait()
        self.assertIsNone(self.ads.get_record(self.row["id"])["analysis_json"]);self.assertIn("已修改",self.view.message.text())
    def test_timeout_cancel_and_retry(self):
        self.analysis();self.endpoint.enqueue(body=response_body(RESULT),delay=1.2);self.view.start.click();self.wait();self.assertIn("超时",self.view.message.text())
        self.endpoint.enqueue(body=response_body(RESULT),delay=.2);self.view.start.click();QTest.qWait(30);self.view.cancel.click();self.wait()
        self.assertIsNone(self.ads.get_record(self.row["id"])["analysis_json"])
        self.endpoint.enqueue(body=response_body(RESULT));self.view.start.click();self.wait();self.assertIn("已保存",self.view.message.text())
    def test_ranking_invalid_filters_clear_previous_data(self):
        self.ads.create_record(self.draft);view=AdPerformanceView(ranking=True);self.addCleanup(view.close)
        controller=AdRankingController(self.ads,view);self.addCleanup(controller.timer.stop)
        self.assertEqual(view.table.rowCount(),1)
        view.start.setDate(view.end.date().addDays(1));view.refresh_requested.emit()
        self.assertEqual(view.table.rowCount(),0);self.assertIn("日期范围",view.message.text())
