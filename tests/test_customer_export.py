from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook

from customer_test_support import CustomerTestCase
from domain.customers import CUSTOMER_COLUMNS, CustomerDraft, CustomerFilters
from services.excel_service import export_customers


class CustomerExportTests(CustomerTestCase):
    def test_excel_types_formula_safety_and_filtered_scope(self):
        mine = self.sales_service.create_customer(CustomerDraft(
            name="=1+1", whatsapp="0012025550123", country="美国", source="WhatsApp",
            estimated_order_amount=Decimal("123.45"), notes="=HYPERLINK(\"https://example.com\")",
            last_contact_time=datetime(2026, 9, 27, 12, 0, tzinfo=timezone.utc),
        ))
        self.sales_service.create_customer(CustomerDraft("Excluded", country="英国"))
        self.other_service.create_customer(CustomerDraft("Not authorized", country="美国"))
        path = Path(self.temp.name) / "customers.xlsx"
        rows = self.sales_service.list_customers(CustomerFilters(country="美国"))
        self.assertEqual(export_customers(rows, path), 1)
        workbook = load_workbook(path)
        try:
            sheet = workbook.active
            self.assertEqual(sheet.max_row, 2)
            self.assertEqual(sheet.max_column, 14)
            self.assertEqual([cell.value for cell in sheet[1]], [label for _, label in CUSTOMER_COLUMNS])
            self.assertEqual(sheet["A2"].value, mine.id)
            self.assertEqual(sheet["B2"].data_type, "s")
            self.assertEqual(sheet["B2"].value, "=1+1")
            self.assertEqual(sheet["C2"].value, "0012025550123")
            self.assertEqual(sheet["C2"].data_type, "s")
            self.assertEqual(sheet["H2"].value, 123.45)
            self.assertEqual(sheet["H2"].number_format, "0.00")
            self.assertEqual(sheet["K2"].data_type, "s")
            self.assertEqual(sheet["J2"].value, mine.last_contact_time.astimezone().replace(tzinfo=None))
            self.assertEqual(sheet.freeze_panes, "A2")
        finally:
            workbook.close()

    def test_empty_export_contains_headers(self):
        path = Path(self.temp.name) / "empty.xlsx"
        self.assertEqual(export_customers([], path), 0)
        workbook = load_workbook(path)
        try:
            self.assertEqual(workbook.active.max_row, 1)
        finally:
            workbook.close()

    def test_failed_export_preserves_existing_file_and_cleans_temp(self):
        path = Path(self.temp.name) / "existing.xlsx"
        path.write_bytes(b"original")
        before = set(Path(self.temp.name).iterdir())
        with patch("services.excel_service.os.replace", side_effect=PermissionError("file locked")):
            with self.assertRaises(PermissionError):
                export_customers([], path)
        self.assertEqual(path.read_bytes(), b"original")
        self.assertEqual(set(Path(self.temp.name).iterdir()), before)

    def test_wrong_file_extension_rejected(self):
        with self.assertRaises(ValueError):
            export_customers([], Path(self.temp.name) / "wrong.csv")
