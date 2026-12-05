import os
from pathlib import Path
import time
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtNetwork import QNetworkProxy
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialog

from ai_test_support import LocalAIEndpoint, response_body, write_config
from controllers.ai_reply_controller import AIReplyController
from controllers.customer_controller import CustomerController
from customer_test_support import CustomerTestCase
from domain.ai_reply import REPLY_TEMPLATES
from domain.customers import CustomerDraft
from services.ai_reply_service import AIReplyService
from ui.ai_reply import AIReplyDialog
from ui.customer_list import CustomerListView

REPLY = "Thank you for your interest in our shoes.\nCould you confirm your preferred sizes and order quantity?"


class ReplyUiTests(CustomerTestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        self.endpoint = LocalAIEndpoint()
        self.addCleanup(self.endpoint.close)
        self.config_path = Path(self.temp.name) / "config.ini"
        write_config(self.config_path, base_url=self.endpoint.base_url)
        self.service_ai = AIReplyService(self.config_path)
        self.customer = self.service.create_customer(CustomerDraft("Reply customer"))
        self.view = AIReplyDialog(self.customer, self.config_path)
        self.controller = AIReplyController(self.service_ai, self.service, self.customer.id, self.view)
        self.controller.client.manager.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self.addCleanup(self.view.close)

    def start(self):
        self.view.category_input.setText("Shoes")
        self.view.chat_input.setPlainText("Customer: I am interested in your shoes.")
        self.view.generate_button.click()

    def wait_finished(self, timeout=3):
        deadline = time.monotonic() + timeout
        while self.controller.client.running and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertFalse(self.controller.client.running)
        self.assertTrue(self.view.generate_button.isEnabled())

    def test_type_switch_has_only_relevant_templates(self):
        for kind, templates in REPLY_TEMPLATES.items():
            self.view.type_input.setCurrentIndex(self.view.type_input.findData(kind))
            self.assertEqual([self.view.template_input.itemText(i) for i in range(self.view.template_input.count())], list(templates))
        invalid = self.service.create_customer(CustomerDraft("Invalid", customer_type="无效客户"))
        dialog = AIReplyDialog(invalid, self.config_path)
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.type_input.currentData(), "")
        self.assertEqual(dialog.template_input.count(), 0)

    def test_generation_and_exact_clipboard_copy_without_sending_or_db_write(self):
        self.endpoint.enqueue(body=response_body({"reply": REPLY}), delay=0.05)
        with patch("ui.ai_reply.QApplication.clipboard") as clipboard:
            self.start()
            self.assertFalse(self.view.copy_button.isEnabled())
            self.assertTrue(self.view.chat_input.isReadOnly())
            self.assertFalse(self.view.type_input.isEnabled())
            self.wait_finished()
            self.assertEqual(self.view.result_output.toPlainText(), REPLY)
            clipboard.assert_not_called()
            self.assertTrue(self.view.copy_button.isEnabled())
            self.view.copy_button.click()
            clipboard.return_value.setText.assert_called_once_with(REPLY)
        self.assertEqual(self.service.get_customer(self.customer.id), self.customer)

    def test_input_changes_invalidate_result_and_disable_copy(self):
        for change in (
            lambda: self.view.category_input.setText("New category"),
            lambda: self.view.chat_input.setPlainText("New chat"),
            lambda: self.view.template_input.setCurrentIndex(1),
            lambda: self.view.type_input.setCurrentIndex(self.view.type_input.findData("C端零售客户")),
        ):
            self.view.show_result(REPLY)
            self.view.set_busy(False)
            change()
            self.assertEqual(self.view.result_output.toPlainText(), "")
            self.assertFalse(self.view.copy_button.isEnabled())

    def test_errors_then_successful_retry(self):
        for status, body, expected in (
            (401, b"private", "API KEY"), (429, b"quota", "额度"), (500, b"error", "不可用"),
            (200, response_body({"reply": "你好"}), "英文"), (200, b"not-json", "解析"),
        ):
            self.endpoint.enqueue(status, body)
            self.start()
            self.wait_finished()
            self.assertIn(expected, self.view.message.text())
            self.assertFalse(self.view.copy_button.isEnabled())
        self.endpoint.enqueue(body=response_body({"reply": REPLY}))
        self.start()
        self.wait_finished()
        self.assertTrue(self.view.copy_button.isEnabled())

    def test_missing_category_or_key_does_not_send(self):
        self.view.chat_input.setPlainText("Customer chat")
        self.view.generate_button.click()
        self.assertIn("产品类别", self.view.message.text())
        write_config(self.config_path, api_key="")
        self.start()
        self.assertIn("API KEY", self.view.message.text())
        self.assertTrue(self.endpoint.requests.empty())

    def test_timeout_cancel_and_close(self):
        write_config(self.config_path, base_url=self.endpoint.base_url, timeout_seconds="1")
        self.endpoint.enqueue(delay=1.3)
        self.start()
        self.wait_finished()
        self.assertIn("超时", self.view.message.text())
        for button in (self.view.cancel_button, self.view.close_button):
            self.endpoint.enqueue(delay=0.2)
            self.start()
            QTest.qWait(50)
            button.click()
            self.wait_finished()
            self.assertFalse(self.view.copy_button.isEnabled())

    def test_permission_and_deleted_customer_prevent_request_or_result(self):
        other = self.other_service.create_customer(CustomerDraft("Other"))
        dialog = AIReplyDialog(other, self.config_path)
        self.addCleanup(dialog.close)
        controller = AIReplyController(self.service_ai, self.sales_service, other.id, dialog)
        dialog.category_input.setText("Shoes")
        dialog.chat_input.setPlainText("Chat")
        dialog.generate_button.click()
        self.assertIn("无权", dialog.message.text())
        self.assertFalse(controller.client.running)
        self.endpoint.enqueue(body=response_body({"reply": REPLY}), delay=0.1)
        self.start()
        self.service.delete_customer(self.customer.id)
        self.wait_finished()
        self.assertIn("不存在", self.view.message.text())
        self.assertFalse(self.view.copy_button.isEnabled())

    def test_customer_list_reply_button_routes_selected_customer(self):
        listing = CustomerListView()
        self.addCleanup(listing.close)
        controller = CustomerController(self.service, listing, self.service_ai)
        self.assertFalse(listing.reply_button.isEnabled())
        listing.table.selectRow(0)
        seen = []

        def inspect_dialog(dialog):
            seen.append(dialog.controller.customer_id)
            self.assertEqual(dialog.type_input.currentData(), self.customer.customer_type)
            return QDialog.DialogCode.Rejected

        with patch.object(AIReplyDialog, "exec", inspect_dialog):
            listing.reply_button.click()
        self.assertEqual(seen, [self.customer.id])
