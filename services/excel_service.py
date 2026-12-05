"""Export a customer snapshot to XLSX, without interpreting user text as formulas."""

from datetime import datetime
from pathlib import Path
import os
import tempfile

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from domain.customers import CUSTOMER_COLUMNS, CustomerData


def export_customers(customers: list[CustomerData], destination: Path) -> int:
    destination = Path(destination)
    if destination.suffix.lower() != ".xlsx":
        raise ValueError("导出文件须使用 .xlsx 扩展名。")
    if len(customers) > 1_048_575:
        raise ValueError("结果超过 Excel 单表行数限制，请缩小筛选范围。")
    workbook = Workbook()
    temporary_path = None
    try:
        sheet = workbook.active
        sheet.title = "客户列表"
        sheet.append([label for _, label in CUSTOMER_COLUMNS])
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="264A70")
        for row_number, customer in enumerate(customers, start=2):
            for column_number, (field, _) in enumerate(CUSTOMER_COLUMNS, start=1):
                value = getattr(customer, field)
                if isinstance(value, datetime):
                    value = value.astimezone().replace(tzinfo=None)
                cell = sheet.cell(row_number, column_number, value)
                if isinstance(value, str):
                    # Even values beginning with =, +, - or @ must remain literal text.
                    cell.data_type = "s"
                    cell.number_format = "@"
                elif field in ("estimated_order_amount", "deal_amount"):
                    cell.number_format = "0.00"
                elif isinstance(value, datetime):
                    cell.number_format = "yyyy-mm-dd hh:mm:ss"
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for index, (field, _) in enumerate(CUSTOMER_COLUMNS, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = (
                36 if field in ("notes", "product_interest") else 23 if "time" in field else 20
            )
        # Write alongside the destination, then atomically replace it only on success.
        with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".xlsx", delete=False) as temp:
            temporary_path = Path(temp.name)
        workbook.save(temporary_path)
        os.replace(temporary_path, destination)
        return len(customers)
    finally:
        workbook.close()
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
