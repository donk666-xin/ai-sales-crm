"""Customer edit/detail views. Controllers handle validation and persistence."""

from decimal import Decimal

from PyQt6.QtCore import QDateTime, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDateTimeEdit, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFormLayout, QLabel, QLineEdit, QPlainTextEdit, QScrollArea, QVBoxLayout, QWidget,
)

from domain.customers import (
    CUSTOMER_STATUSES, CUSTOMER_TYPES, SOURCE_SUGGESTIONS, CustomerData, CustomerDraft,
    display_time,
)


class CustomerDialog(QDialog):
    save_requested = pyqtSignal(object)

    def __init__(self, customer: CustomerData | None = None, *, read_only=False, parent=None):
        super().__init__(parent)
        self.setWindowTitle("客户详情" if read_only else "编辑客户" if customer else "新增客户")
        self.resize(560, 720)
        layout = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        form = QFormLayout(body)
        scroll.setWidget(body)
        layout.addWidget(scroll)
        self.name_input = QLineEdit()
        self.name_input.setMaxLength(100)
        self.whatsapp_input = QLineEdit()
        self.whatsapp_input.setMaxLength(40)
        self.whatsapp_input.setPlaceholderText("例如 +1 202 555 0123（可留空）")
        self.country_input = QLineEdit()
        self.country_input.setMaxLength(100)
        self.source_input = QComboBox()
        self.source_input.setEditable(True)
        self.source_input.addItems(["", *SOURCE_SUGGESTIONS])
        self.source_input.lineEdit().setMaxLength(100)
        self.type_input = QComboBox()
        self.type_input.addItems(CUSTOMER_TYPES)
        self.interest_input = QLineEdit()
        self.interest_input.setMaxLength(500)
        self.amount_input = QDoubleSpinBox()
        self.amount_input.setRange(0, 999999999.99)
        self.amount_input.setDecimals(2)
        self.amount_input.setGroupSeparatorShown(True)
        self.status_input = QComboBox()
        self.status_input.addItems(CUSTOMER_STATUSES)
        self._read_only = read_only
        self.deal_checkbox = QCheckBox("填写实际成交金额（空值表示尚未补录）")
        self.deal_input = QDoubleSpinBox()
        self.deal_input.setRange(0, 999999999.99)
        self.deal_input.setDecimals(2)
        self.closed_checkbox = QCheckBox("填写成交时间（首次成交留空则记录当前时间）")
        self.closed_input = QDateTimeEdit(QDateTime.currentDateTime())
        self.closed_input.setCalendarPopup(True)
        self.closed_input.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.status_input.currentTextChanged.connect(self._update_deal_inputs)
        self.deal_checkbox.toggled.connect(self._update_deal_inputs)
        self.closed_checkbox.toggled.connect(self._update_deal_inputs)
        self.contact_checkbox = QCheckBox("填写最后联系时间（本地时间）")
        self.contact_input = QDateTimeEdit(QDateTime.currentDateTime())
        self.contact_input.setCalendarPopup(True)
        self.contact_input.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.contact_input.setEnabled(False)
        self.contact_checkbox.toggled.connect(self.contact_input.setEnabled)
        self.notes_input = QPlainTextEdit()
        self.notes_input.setPlaceholderText("最多 5000 个字符")
        self.notes_input.setMaximumHeight(120)
        for label, field in (
            ("姓名 *", self.name_input), ("WhatsApp号码", self.whatsapp_input),
            ("国家", self.country_input), ("客户来源", self.source_input), ("客户类型", self.type_input),
            ("产品兴趣", self.interest_input), ("预计订单金额", self.amount_input),
            ("客户状态", self.status_input), ("", self.contact_checkbox),
            ("最后联系时间", self.contact_input), ("备注", self.notes_input),
            ("", self.deal_checkbox), ("实际成交金额", self.deal_input),
            ("", self.closed_checkbox), ("成交时间（本地）", self.closed_input),
        ):
            form.addRow(label, field)
        if customer:
            self.name_input.setText(customer.name)
            self.whatsapp_input.setText(customer.whatsapp)
            self.country_input.setText(customer.country)
            self.source_input.setCurrentText(customer.source)
            self.type_input.setCurrentText(customer.customer_type)
            self.interest_input.setText(customer.product_interest)
            self.amount_input.setValue(float(customer.estimated_order_amount))
            self.status_input.setCurrentText(customer.status)
            self.notes_input.setPlainText(customer.notes)
            if customer.deal_amount is not None:
                self.deal_checkbox.setChecked(True)
                self.deal_input.setValue(float(customer.deal_amount))
            if customer.closed_time is not None:
                self.closed_checkbox.setChecked(True)
                self.closed_input.setDateTime(QDateTime.fromSecsSinceEpoch(int(customer.closed_time.timestamp())))
            if customer.last_contact_time:
                self.contact_checkbox.setChecked(True)
                self.contact_input.setDateTime(QDateTime.fromSecsSinceEpoch(int(customer.last_contact_time.timestamp())))
            form.addRow("ID", QLabel(str(customer.id)))
            form.addRow("创建时间（本地）", QLabel(display_time(customer.created_time)))
        self.message = QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.buttons = QDialogButtonBox()
        if read_only:
            for field in (self.name_input, self.whatsapp_input, self.country_input, self.interest_input, self.notes_input):
                field.setReadOnly(True)
            for field in (self.source_input, self.type_input, self.amount_input, self.status_input, self.contact_checkbox, self.contact_input):
                field.setEnabled(False)
            self.buttons.addButton("关闭", QDialogButtonBox.ButtonRole.RejectRole)
        else:
            self.save_button = self.buttons.addButton("保存", QDialogButtonBox.ButtonRole.AcceptRole)
            self.buttons.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
            self.buttons.accepted.connect(lambda: self.save_requested.emit(self.draft()))
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self._update_deal_inputs()

    def _update_deal_inputs(self, *_):
        enabled = self.status_input.currentText() == "成交" and not self._read_only
        self.deal_checkbox.setEnabled(enabled)
        self.closed_checkbox.setEnabled(enabled)
        self.deal_input.setEnabled(enabled and self.deal_checkbox.isChecked())
        self.closed_input.setEnabled(enabled and self.closed_checkbox.isChecked())

    def draft(self) -> CustomerDraft:
        contact = self.contact_input.dateTime().toPyDateTime().astimezone() if self.contact_checkbox.isChecked() else None
        return CustomerDraft(
            name=self.name_input.text(), whatsapp=self.whatsapp_input.text(), country=self.country_input.text(),
            source=self.source_input.currentText(), customer_type=self.type_input.currentText(),
            product_interest=self.interest_input.text(), estimated_order_amount=Decimal(str(self.amount_input.value())),
            status=self.status_input.currentText(), last_contact_time=contact, notes=self.notes_input.toPlainText(),
            deal_amount=Decimal(str(self.deal_input.value())) if self.status_input.currentText() == "成交" and self.deal_checkbox.isChecked() else None,
            closed_time=self.closed_input.dateTime().toPyDateTime().astimezone() if self.status_input.currentText() == "成交" and self.closed_checkbox.isChecked() else None,
        )

    def show_error(self, message: str) -> None:
        self.message.setText(message)
