"""Customer list View: input widgets, selection and presentation only."""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QGridLayout, QHeaderView, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QTableView, QVBoxLayout, QWidget,
)

from domain.customers import CUSTOMER_STATUSES, CUSTOMER_TYPES, CustomerFilters
from ui.customer_dialog import CustomerDialog
from ui.customer_table_model import CustomerTableModel


class CustomerListView(QWidget):
    search_requested = pyqtSignal()
    add_requested = pyqtSignal()
    edit_requested = pyqtSignal()
    delete_requested = pyqtSignal()
    detail_requested = pyqtSignal()
    export_requested = pyqtSignal()
    ai_requested = pyqtSignal()
    reply_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        filters = QGridLayout()
        self.keyword_input = QLineEdit()
        self.keyword_input.setPlaceholderText("姓名、号码、国家、来源、产品兴趣或备注")
        self.country_input = QLineEdit()
        self.country_input.setPlaceholderText("国家（精确匹配）")
        self.source_input = QLineEdit()
        self.source_input.setPlaceholderText("来源（精确匹配）")
        self.type_input = QComboBox()
        self.type_input.addItem("全部类型", "")
        for value in CUSTOMER_TYPES:
            self.type_input.addItem(value, value)
        self.status_input = QComboBox()
        self.status_input.addItem("全部状态", "")
        for value in CUSTOMER_STATUSES:
            self.status_input.addItem(value, value)
        self.search_button = QPushButton("搜索 / 筛选")
        self.reset_button = QPushButton("重置")
        filters.addWidget(self.keyword_input, 0, 0, 1, 3)
        filters.addWidget(self.search_button, 0, 3)
        filters.addWidget(self.reset_button, 0, 4)
        for column, widget in enumerate((self.country_input, self.source_input, self.type_input, self.status_input)):
            filters.addWidget(widget, 1, column)
        layout.addLayout(filters)
        actions = QHBoxLayout()
        for attribute, text, signal in (
            ("add_button", "新增客户", self.add_requested), ("edit_button", "编辑客户", self.edit_requested),
            ("delete_button", "删除客户", self.delete_requested), ("detail_button", "查看详情", self.detail_requested),
            ("export_button", "导出 Excel（当前筛选）", self.export_requested),
            ("ai_button", "AI分析", self.ai_requested),
            ("reply_button", "AI回复", self.reply_requested),
        ):
            button = QPushButton(text)
            button.clicked.connect(lambda checked=False, target=signal: target.emit())
            setattr(self, attribute, button)
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)
        self.model = CustomerTableModel(self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setDefaultSectionSize(145)
        self.table.setColumnWidth(0, 65)
        self.table.setColumnWidth(9, 175)
        self.table.setColumnWidth(11, 175)
        layout.addWidget(self.table)
        self.message = QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.search_button.clicked.connect(lambda: self.search_requested.emit())
        self.reset_button.clicked.connect(self.reset_filters)
        for entry in (self.keyword_input, self.country_input, self.source_input):
            entry.returnPressed.connect(self.search_requested.emit)
        self.table.doubleClicked.connect(lambda index: self.detail_requested.emit())
        self.table.selectionModel().selectionChanged.connect(self.update_actions)
        self.update_actions()

    def filters(self) -> CustomerFilters:
        return CustomerFilters(
            keyword=self.keyword_input.text(), country=self.country_input.text(), source=self.source_input.text(),
            customer_type=self.type_input.currentData(), status=self.status_input.currentData(),
        )

    def reset_filters(self):
        for entry in (self.keyword_input, self.country_input, self.source_input):
            entry.clear()
        self.type_input.setCurrentIndex(0)
        self.status_input.setCurrentIndex(0)
        self.search_requested.emit()

    def selected_id(self) -> int | None:
        rows = self.table.selectionModel().selectedRows()
        return self.model.customers[rows[0].row()].id if rows else None

    def update_actions(self, *_):
        enabled = self.selected_id() is not None
        for button in (self.edit_button, self.delete_button, self.detail_button, self.ai_button, self.reply_button):
            button.setEnabled(enabled)

    def set_customers(self, customers):
        self.model.set_customers(customers)
        self.update_actions()
        self.show_message(f"共 {len(customers)} 位客户 · 时间按本地时区显示")

    def show_message(self, message: str):
        self.message.setText(message)

    def make_dialog(self, customer=None, *, read_only=False):
        return CustomerDialog(customer, read_only=read_only, parent=self)

    def confirm_delete(self, customer) -> bool:
        box = QMessageBox(self)
        box.setWindowTitle("删除客户")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"确定删除客户“{customer.name}”（ID：{customer.id}）？此操作不可撤销。")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        return box.exec() == QMessageBox.StandardButton.Yes

    def export_path(self) -> str:
        dialog = QFileDialog(self, "导出当前筛选结果")
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setNameFilter("Excel 工作簿 (*.xlsx)")
        dialog.setDefaultSuffix("xlsx")
        dialog.selectFile("客户列表.xlsx")
        return dialog.selectedFiles()[0] if dialog.exec() else ""
