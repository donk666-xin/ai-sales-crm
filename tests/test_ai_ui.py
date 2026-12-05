import json
import os
from pathlib import Path
import time
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtNetwork import QNetworkProxy
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialog

from ai_test_support import LocalAIEndpoint, RESULT, write_config
from controllers.ai_controller import AIAnalysisController
from controllers.customer_controller import CustomerController
from customer_test_support import CustomerTestCase
from domain.customers import CustomerDraft
from services.ai_service import AIService
from ui.ai_analysis import AIAnalysisDialog
from ui.customer_list import CustomerListView


class AIUiTests(CustomerTestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        self.endpoint = LocalAIEndpoint()
        self.addCleanup(self.endpoint.close)
        self.config_path = Path(self.temp.name) / "config.ini"
        write_config(self.config_path, base_url=self.endpoint.base_url)
        self.ai = AIService(self.config_path)
        self.customer = self.service.create_customer(CustomerDraft("AI test customer"))
        self.view = AIAnalysisDialog(self.customer, self.config_path)
        self.controller = AIAnalysisController(self.ai, self.service, self.customer.id, self.view)
        self.controller.client.manager.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self.addCleanup(self.view.close)

    def wait_finished(self, timeout=3):
        deadline = time.monotonic() + timeout
        while self.controller.client.running and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertFalse(self.controller.client.running)
        self.assertTrue(self.view.analyze_button.isEnabled())

    def start(self, history="500 件，预算 5000 USD"):
        self.view.chat_input.setPlainText(history)
        self.view.analyze_button.click()

    def test_async_success_no_database_write_and_input_changes_clear_result(self):
        self.endpoint.enqueue(delay=0.05)
        self.start()
        self.assertTrue(self.controller.client.running)
        self.assertFalse(self.view.analyze_button.isEnabled())
        self.assertTrue(self.view.chat_input.isReadOnly())
        self.wait_finished()
        self.assertEqual(json.loads(self.view.result_output.toPlainText()), RESULT)
        self.assertEqual(self.service.get_customer(self.customer.id), self.customer)
        self.view.chat_input.setPlainText("different conversation")
        self.assertEqual(self.view.result_output.toPlainText(), "")

    def test_errors_and_retry(self):
        for status, body, expected in ((401, b"private key", "API KEY"), (429, b"quota", "额度"), (500, b"fail", "不可用"), (200, b"bad JSON", "解析")):
            self.endpoint.enqueue(status, body)
            self.start()
            self.wait_finished()
            self.assertIn(expected, self.view.message.text())
            self.assertEqual(self.view.result_output.toPlainText(), "")
        self.endpoint.enqueue()
        self.start()
        self.wait_finished()
        self.assertEqual(json.loads(self.view.result_output.toPlainText()), RESULT)

    def test_timeout_returns_control(self):
        write_config(self.config_path, base_url=self.endpoint.base_url, timeout_seconds="1")
        self.endpoint.enqueue(delay=1.4)
        self.start()
        self.wait_finished()
        self.assertIn("超时", self.view.message.text())

    def test_cancel_then_retry_and_close_pending(self):
        self.endpoint.enqueue(delay=0.4)
        self.start()
        QTest.qWait(50)
        self.view.cancel_button.click()
        self.wait_finished()
        self.assertIn("取消", self.view.message.text())
        self.assertEqual(self.view.result_output.toPlainText(), "")
        self.endpoint.enqueue()
        self.start()
        self.wait_finished()
        self.assertEqual(json.loads(self.view.result_output.toPlainText()), RESULT)
        self.endpoint.enqueue(delay=0.4)
        self.start()
        QTest.qWait(50)
        self.view.close_button.click()
        self.wait_finished()
        self.assertFalse(self.controller.client.running)

    def test_empty_missing_key_and_stale_customer_do_not_send(self):
        self.start("")
        self.assertIn("聊天记录", self.view.message.text())
        write_config(self.config_path, base_url=self.endpoint.base_url, api_key="")
        self.start()
        self.assertIn("API KEY", self.view.message.text())
        self.service.delete_customer(self.customer.id)
        self.start()
        self.assertIn("不存在", self.view.message.text())
        self.assertTrue(self.endpoint.requests.empty())

    def test_permission_checked_before_request(self):
        other = self.other_service.create_customer(CustomerDraft("Other user's customer"))
        dialog = AIAnalysisDialog(other, self.config_path)
        self.addCleanup(dialog.close)
        controller = AIAnalysisController(self.ai, self.sales_service, other.id, dialog)
        dialog.chat_input.setPlainText("test chat")
        dialog.analyze_button.click()
        self.assertIn("无权", dialog.message.text())
        self.assertFalse(controller.client.running)
        self.assertTrue(self.endpoint.requests.empty())

    def test_redirect_is_not_followed(self):
        self.endpoint.enqueue(302, headers={"Location": self.endpoint.base_url + "/other"})
        self.start()
        self.wait_finished()
        self.assertIn("重定向", self.view.message.text())
        self.assertEqual(self.endpoint.requests.qsize(), 1)

    def test_customer_list_button_opens_selected_customer(self):
        listing = CustomerListView()
        self.addCleanup(listing.close)
        controller = CustomerController(self.service, listing, self.ai)
        self.assertFalse(listing.ai_button.isEnabled())
        listing.table.selectRow(0)
        seen = []

        def inspect_dialog(dialog):
            self.assertEqual(dialog.controller.customer_id, self.customer.id)
            seen.append(True)
            return QDialog.DialogCode.Rejected

        with patch.object(AIAnalysisDialog, "exec", inspect_dialog):
            listing.ai_button.click()
        self.assertEqual(seen, [True])
