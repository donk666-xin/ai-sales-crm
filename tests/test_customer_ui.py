from datetime import datetime, timezone
import os
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QDialog
from openpyxl import load_workbook

from controllers.customer_controller import CustomerController
from customer_test_support import CustomerTestCase
from domain.customers import CustomerDraft
from ui.customer_dialog import CustomerDialog
from ui.customer_list import CustomerListView


class CustomerUiTests(CustomerTestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        self.view = CustomerListView()
        self.controller = CustomerController(self.service, self.view)
        self.addCleanup(self.view.close)

    def test_add_validation_and_edit_through_controller(self):
        def add_dialog(dialog):
            dialog.save_button.click()
            self.assertNotEqual(dialog.result(), QDialog.DialogCode.Accepted)
            self.assertTrue(dialog.message.text())
            dialog.name_input.setText("New Customer")
            dialog.whatsapp_input.setText("+1 202 555 0123")
            dialog.save_button.click()
            self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
            return dialog.result()

        with patch.object(CustomerDialog, "exec", add_dialog):
            self.view.add_button.click()
        self.assertEqual(self.view.model.rowCount(), 1)
        customer_id = self.view.model.customers[0].id
        self.view.table.selectRow(0)

        def edit_dialog(dialog):
            self.assertEqual(dialog.name_input.text(), "New Customer")
            dialog.name_input.setText("Updated")
            dialog.status_input.setCurrentText("谈判中")
            dialog.save_button.click()
            return dialog.result()

        with patch.object(CustomerDialog, "exec", edit_dialog):
            self.view.edit_button.click()
        self.assertEqual(self.service.get_customer(customer_id).name, "Updated")
        self.assertEqual(self.view.model.customers[0].status, "谈判中")

    def test_delete_requires_confirmation(self):
        customer = self.service.create_customer(CustomerDraft("Delete me"))
        self.controller.refresh()
        self.assertFalse(self.view.delete_button.isEnabled())
        self.view.table.selectRow(0)
        with patch.object(self.view, "confirm_delete", return_value=False):
            self.view.delete_button.click()
        self.assertEqual(self.service.get_customer(customer.id).name, "Delete me")
        with patch.object(self.view, "confirm_delete", return_value=True):
            self.view.delete_button.click()
        self.assertEqual(self.view.model.rowCount(), 0)
        self.assertFalse(self.view.edit_button.isEnabled())

    def test_search_filter_reset_and_export_buttons(self):
        self.service.create_customer(CustomerDraft("Alice", country="美国", status="成交"))
        self.service.create_customer(CustomerDraft("Bob", country="英国"))
        self.view.keyword_input.setText("Alice")
        self.view.country_input.setText("美国")
        self.view.status_input.setCurrentText("成交")
        self.view.search_button.click()
        self.assertEqual(self.view.model.rowCount(), 1)
        path = Path(self.temp.name) / "filtered.xlsx"
        with patch.object(self.view, "export_path", return_value=str(path)):
            self.view.export_button.click()
        workbook = load_workbook(path)
        try:
            self.assertEqual(workbook.active.max_row, 2)
            self.assertEqual(workbook.active["B2"].value, "Alice")
        finally:
            workbook.close()
        self.view.reset_button.click()
        self.assertEqual(self.view.model.rowCount(), 2)

    def test_details_are_read_only_and_contact_time_round_trips(self):
        timestamp = datetime(2026, 9, 27, 12, 30, tzinfo=timezone.utc)
        customer = self.service.create_customer(CustomerDraft("Details", last_contact_time=timestamp))
        self.controller.refresh()
        self.view.table.selectRow(0)
        seen = []

        def details(dialog):
            self.assertTrue(dialog.name_input.isReadOnly())
            self.assertFalse(dialog.status_input.isEnabled())
            self.assertFalse(hasattr(dialog, "save_button"))
            self.assertEqual(dialog.draft().last_contact_time, timestamp)
            seen.append(True)
            return QDialog.DialogCode.Rejected

        with patch.object(CustomerDialog, "exec", details):
            self.view.table.doubleClicked.emit(self.view.model.index(0, 0))
        self.assertEqual(seen, [True])
        dialog = CustomerDialog(customer)
        self.addCleanup(dialog.close)
        dialog.contact_checkbox.setChecked(False)
        self.assertIsNone(dialog.draft().last_contact_time)

    def test_stale_selection_and_export_failure_show_errors(self):
        customer = self.service.create_customer(CustomerDraft("Gone"))
        self.controller.refresh()
        self.view.table.selectRow(0)
        self.service.delete_customer(customer.id)
        self.view.detail_button.click()
        self.assertIn("不存在", self.view.message.text())
        with patch.object(self.view, "export_path", return_value=str(Path(self.temp.name) / "x.xlsx")):
            with patch("controllers.customer_controller.export_customers", side_effect=PermissionError("locked")):
                self.view.export_button.click()
        self.assertIn("导出失败", self.view.message.text())

    def test_cancel_add_and_export_do_not_write(self):
        with patch.object(CustomerDialog, "exec", return_value=QDialog.DialogCode.Rejected):
            self.view.add_button.click()
        self.assertEqual(self.service.list_customers(), [])
        with patch.object(self.view, "export_path", return_value=""), patch("controllers.customer_controller.export_customers") as export:
            self.view.export_button.click()
            export.assert_not_called()
