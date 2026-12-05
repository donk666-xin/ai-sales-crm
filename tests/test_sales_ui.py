"""UI workflow: create, remind, contact, close, export and delete a customer."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import os
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication
from openpyxl import load_workbook

from controllers.customer_controller import CustomerController
from controllers.sales_controller import SalesController
from customer_test_support import CustomerTestCase
from domain.customers import CustomerDraft
from services.sales_service import SalesService
from ui.customer_dialog import CustomerDialog
from ui.customer_list import CustomerListView
from ui.sales_overview import SalesOverview


class SalesUiTests(CustomerTestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        self.view = SalesOverview()
        self.listing = CustomerListView()
        self.customers = CustomerController(self.service, self.listing)
        self.sales = SalesController(SalesService(self.service), self.view)
        self.customers.customers_changed.connect(self.sales.refresh)
        self.sales.customers_changed.connect(self.customers.refresh)
        self.view.edit_requested.connect(self.customers.edit_customer_id)
        self.addCleanup(self.view.close)
        self.addCleanup(self.listing.close)
        self.addCleanup(self.sales.timer.stop)

    def test_full_customer_contact_deal_export_delete_flow(self):
        def add(dialog):
            dialog.name_input.setText("Full flow")
            dialog.country_input.setText("美国")
            dialog.source_input.setCurrentText("Facebook")
            dialog.save_button.click()
            return dialog.result()
        with patch.object(CustomerDialog, "exec", add):
            self.listing.add_button.click()
        customer = self.service.list_customers()[0]
        self.assertEqual(self.view.metric_labels["total"].text(), "1")
        self.assertEqual(self.view.metric_labels["conversion_rate"].text(), "0.00%")
        # Simulate a later follow-up by editing the real customer form.
        def due(dialog):
            from PyQt6.QtCore import QDateTime
            dialog.contact_checkbox.setChecked(True)
            dialog.contact_input.setDateTime(QDateTime.fromSecsSinceEpoch(int((datetime.now(timezone.utc)-timedelta(days=8)).timestamp())))
            dialog.save_button.click()
            return dialog.result()
        self.listing.table.selectRow(0)
        with patch.object(CustomerDialog, "exec", due):
            self.listing.edit_button.click()
        self.assertEqual(self.view.reminder_table.rowCount(), 1)
        self.assertEqual(self.view.reminder_table.item(0, 0).text(), "沉睡客户")
        self.view.reminder_table.selectRow(0)
        self.view.contact_button.click()
        self.assertEqual(self.view.reminder_table.rowCount(), 0)
        self.assertEqual(self.service.get_customer(customer.id).status, "已联系")
        self.assertEqual(self.listing.model.customers[0].status, "已联系")

        def close_deal(dialog):
            dialog.status_input.setCurrentText("成交")
            dialog.deal_checkbox.setChecked(True)
            dialog.deal_input.setValue(321.09)
            dialog.save_button.click()
            return dialog.result()
        self.listing.table.selectRow(0)
        with patch.object(CustomerDialog, "exec", close_deal):
            self.listing.edit_button.click()
        self.assertEqual(self.view.metric_labels["won"].text(), "1")
        self.assertEqual(self.view.metric_labels["deal_amount"].text(), "321.09")
        self.assertEqual(self.view.metric_labels["conversion_rate"].text(), "100.00%")
        self.assertEqual(sum(row.won for row in self.view.snapshot.monthly), 1)
        self.assertEqual(self.view.country_table.item(0, 0).text(), "美国")
        self.assertEqual(self.view.source_table.item(0, 0).text(), "Facebook")
        output = Path(self.temp.name) / "deal.xlsx"
        with patch.object(self.listing, "export_path", return_value=str(output)):
            self.listing.export_button.click()
        book = load_workbook(output)
        try:
            self.assertEqual(book.active["M2"].value, 321.09)
            self.assertEqual(book.active["M2"].number_format, "0.00")
            self.assertIsInstance(book.active["N2"].value, datetime)
        finally:
            book.close()
        self.listing.table.selectRow(0)
        with patch.object(self.listing, "confirm_delete", return_value=True):
            self.listing.delete_button.click()
        self.assertEqual(self.view.metric_labels["total"].text(), "0")
        self.assertEqual(self.view.metric_labels["deal_amount"].text(), "0.00")

    def test_timer_filter_year_and_open_customer(self):
        for days in (1, 3, 7):
            self.service.create_customer(CustomerDraft(f"Due {days}", last_contact_time=datetime.now(timezone.utc)-timedelta(days=days)))
        self.assertEqual(self.sales.timer.interval(), 60000)
        self.sales.timer.timeout.emit()
        self.assertEqual(self.view.reminder_table.rowCount(), 3)
        self.view.level_input.setCurrentText("重点提醒")
        self.assertEqual(self.view.reminder_table.rowCount(), 1)
        self.view.reminder_table.selectRow(0)
        seen = []
        def edit(dialog):
            seen.append(dialog.name_input.text())
            return 0
        with patch.object(CustomerDialog, "exec", edit):
            self.view.edit_button.click()
        self.assertEqual(seen, ["Due 3"])
        self.view.year_input.setValue(2024)
        self.assertEqual(self.view.month_table.rowCount(), 12)
        self.assertEqual(self.view.month_table.item(0, 0).text(), "2024-01")
        self.assertEqual(self.view.metric_labels["total"].text(), "3")

    def test_failures_clear_stale_statistics(self):
        self.service.create_customer(CustomerDraft("Visible"))
        self.sales.refresh()
        with patch.object(self.sales.service, "snapshot", side_effect=RuntimeError("private details")):
            with self.assertLogs("controllers.sales_controller", level="ERROR"):
                self.view.refresh_button.click()
        self.assertEqual(self.view.metric_labels["total"].text(), "—")
        self.assertIsNone(self.view.snapshot)
        self.assertEqual(self.view.month_table.rowCount(), 0)
        self.assertNotIn("private", self.view.message.text())

    def test_deal_dialog_fields_readonly_and_reopening(self):
        customer = self.service.create_customer(CustomerDraft("Won", status="成交", deal_amount=Decimal("10.01")))
        dialog = CustomerDialog(customer, read_only=True)
        self.addCleanup(dialog.close)
        self.assertFalse(dialog.deal_input.isEnabled())
        self.assertFalse(dialog.closed_input.isEnabled())
        editable = CustomerDialog(customer)
        self.addCleanup(editable.close)
        self.assertEqual(editable.draft().deal_amount, Decimal("10.01"))
        editable.status_input.setCurrentText("谈判中")
        self.assertIsNone(editable.draft().deal_amount)
        self.assertIsNone(editable.draft().closed_time)
