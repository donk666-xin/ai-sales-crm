import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from PyQt6.QtWidgets import QApplication
from PyQt6.QtNetwork import QNetworkProxy
from PyQt6.QtTest import QTest
from customer_test_support import CustomerTestCase
from ai_test_support import LocalAIEndpoint, response_body, write_config
from test_operations import plan_for
from domain.customers import CustomerDraft
from services.operations_service import OperationsService
from services.operations_ai_service import OperationsAIService
from controllers.operations_controller import OperationsController
from ui.operations import OperationsView


class OperationsUITests(CustomerTestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        self.customer = self.sales_service.create_customer(CustomerDraft("John", country="US", customer_type="B端批发客户",
            last_contact_time=datetime.now(timezone.utc)-timedelta(days=7)))
        self.endpoint = LocalAIEndpoint(); self.addCleanup(self.endpoint.close)
        config = Path(self.temp.name)/"ai.ini"; write_config(config, base_url=self.endpoint.base_url, timeout_seconds="1")
        self.ai = OperationsAIService(config); self.ops = OperationsService(self.engine, self.sales)
        self.view = OperationsView(); self.controller = OperationsController(self.ops, self.ai, self.view)
        self.controller.timer.stop(); self.controller.start_timer.stop()
        self.controller.client.manager.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self.addCleanup(self.view.close); self.addCleanup(self.controller.shutdown)

    def wait(self):
        end = time.monotonic()+3
        while self.controller.client.running and time.monotonic() < end: QTest.qWait(10)
        self.assertFalse(self.controller.client.running)

    def enqueue(self, **kwargs): self.endpoint.enqueue(body=response_body(plan_for(self.ops.snapshot())), **kwargs)

    def test_generate_history_copy_and_no_duplicate(self):
        self.enqueue(); self.view.generate.click(); self.wait()
        self.assertEqual(self.ops.list_reports()[0]["status"], "complete")
        self.assertIn("John", self.view.report.toPlainText())
        self.assertIn("新品目录", self.view.report.toPlainText())
        self.view.copy.click(); self.assertEqual(self.app.clipboard().text(), self.view.report.toPlainText())
        self.view.generate.click(); self.assertEqual(self.endpoint.requests.qsize(), 1)

    def test_reminders_and_open_customer_work_without_key(self):
        write_config(self.ai.config_path, api_key="")
        self.assertEqual(self.view.tables["followups"].rowCount(), 1)
        selected = []; self.view.edit_requested.connect(selected.append)
        self.view.tabs.setCurrentWidget(self.view.tables["followups"])
        self.view.tables["followups"].selectRow(0); self.view.open_customer.click()
        self.assertEqual(selected, [self.customer.id])
        self.view.generate.click(); self.assertIn("API KEY", self.view.message.text())
        self.assertEqual(self.ops.list_reports(), [])
        self.sales_service.record_contact(self.customer.id); self.view.refresh.click()
        self.assertEqual(self.view.tables["followups"].rowCount(), 0)

    def test_morning_schedule_opt_out_and_midnight_new_plan(self):
        self.assertEqual(self.controller.hour, 9)
        with patch("controllers.growth_dashboard_controller.datetime") as clock:
            clock.now.return_value = datetime(2026, 9, 28, 8); self.controller.tick()
            self.assertFalse(self.controller.client.running)
            clock.now.return_value = datetime(2026, 9, 28, 9); self.view.auto.setChecked(False); self.controller.tick()
            self.assertFalse(self.controller.client.running)
            self.view.auto.setChecked(True); self.enqueue(); self.controller.tick(); self.wait()
        tomorrow = self.ops.snapshot(now=datetime.now().astimezone()+timedelta(days=1))
        with patch.object(self.ops, "snapshot", return_value=tomorrow):
            self.endpoint.enqueue(body=response_body(plan_for(tomorrow))); self.controller.generate(False); self.wait()
        self.assertEqual(len(self.ops.list_reports()), 2)

    def test_timeout_manual_retry_and_cancellation(self):
        self.enqueue(delay=1.2); self.view.generate.click(); self.wait()
        self.assertEqual(self.ops.list_reports()[0]["status"], "failed")
        self.controller.generate(False); self.assertFalse(self.controller.client.running)
        self.enqueue(); self.view.generate.click(); self.wait()
        self.assertEqual(self.ops.list_reports()[0]["status"], "complete")
        self.view.currency.setCurrentText("EUR"); self.enqueue(delay=.2); self.view.generate.click()
        QTest.qWait(30); self.view.cancel.click(); self.wait()
        self.assertEqual(self.ops.list_reports()[0]["status"], "failed")

    def test_unknown_ai_ids_fail_and_permission_change_clears_page(self):
        bad = plan_for(self.ops.snapshot()); bad["今日重点客户"][0]["id"] = 99999
        self.endpoint.enqueue(body=response_body(bad)); self.view.generate.click(); self.wait()
        self.assertEqual(self.ops.list_reports()[0]["status"], "failed")
        self.assertEqual(self.view.report.toPlainText(), "")
        self.ops.actor = self.other; self.controller.refresh()
        self.assertEqual(self.view.history.count(), 1)
        self.assertEqual(self.view.tables["customers"].rowCount(), 0)
