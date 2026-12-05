"""Sales reply View with dependent templates and explicit clipboard copying."""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout,
)

from domain.ai_analysis import MAX_CHAT_CHARACTERS
from domain.ai_reply import REPLY_TEMPLATES, ReplyDraft


class AIReplyDialog(QDialog):
    generation_requested = pyqtSignal(object)
    cancel_requested = pyqtSignal()

    def __init__(self, customer, config_path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("AI 销售回复助手")
        self.resize(680, 760)
        layout = QVBoxLayout(self)
        identity = QLabel(f"客户：{customer.name}（ID：{customer.id}）")
        identity.setTextFormat(Qt.TextFormat.PlainText)
        identity.setWordWrap(True)
        layout.addWidget(identity)
        hint = QLabel("填写聊天记录、客户类型和产品类别，选择场景生成英文回复。输入内容将发送至配置的 AI 服务。")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        configuration = QLabel(f"配置文件：{config_path}")
        configuration.setTextFormat(Qt.TextFormat.PlainText)
        configuration.setWordWrap(True)
        layout.addWidget(configuration)
        form = QFormLayout()
        self.type_input = QComboBox()
        self.type_input.addItem("请选择客户类型", "")
        for kind in REPLY_TEMPLATES:
            self.type_input.addItem(kind, kind)
        index = self.type_input.findData(customer.customer_type)
        self.type_input.setCurrentIndex(max(index, 0))
        self.category_input = QLineEdit()
        self.category_input.setMaxLength(200)
        self.category_input.setPlaceholderText("例如：服装、运动鞋、家居用品")
        self.template_input = QComboBox()
        form.addRow("客户类型", self.type_input)
        form.addRow("产品类别 *", self.category_input)
        form.addRow("回复场景", self.template_input)
        layout.addLayout(form)
        self.chat_input = QPlainTextEdit()
        self.chat_input.setPlaceholderText("粘贴客户聊天记录，建议注明 Customer / Sales，并包含已确认的价格或产品信息。")
        layout.addWidget(self.chat_input, 1)
        self.counter = QLabel()
        layout.addWidget(self.counter)
        actions = QHBoxLayout()
        self.generate_button = QPushButton("生成英文回复")
        self.cancel_button = QPushButton("取消生成")
        self.cancel_button.setEnabled(False)
        self.copy_button = QPushButton("复制回复")
        self.copy_button.setEnabled(False)
        self.close_button = QPushButton("关闭")
        for button in (self.generate_button, self.cancel_button, self.copy_button, self.close_button):
            actions.addWidget(button)
        layout.addLayout(actions)
        self.message = QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        layout.addWidget(QLabel("英文回复建议"))
        self.result_output = QPlainTextEdit()
        self.result_output.setReadOnly(True)
        layout.addWidget(self.result_output, 1)
        self.type_input.currentIndexChanged.connect(self._update_templates)
        self.category_input.textChanged.connect(self.clear_result)
        self.template_input.currentIndexChanged.connect(self.clear_result)
        self.chat_input.textChanged.connect(self._input_changed)
        self.generate_button.clicked.connect(lambda: self.generation_requested.emit(self.draft()))
        self.cancel_button.clicked.connect(lambda: self.cancel_requested.emit())
        self.copy_button.clicked.connect(self.copy_reply)
        self.close_button.clicked.connect(self.reject)
        self._update_templates()
        self._input_changed()

    def _update_templates(self, *_):
        self.template_input.clear()
        self.template_input.addItems(REPLY_TEMPLATES.get(self.type_input.currentData(), {}))
        self.clear_result()

    def _input_changed(self):
        self.counter.setText(f"{len(self.chat_input.toPlainText())} / {MAX_CHAT_CHARACTERS} 字符")
        self.clear_result()

    def draft(self):
        return ReplyDraft(self.chat_input.toPlainText(), self.type_input.currentData(), self.category_input.text(), self.template_input.currentText())

    def clear_result(self, *_):
        self.result_output.clear()
        self.copy_button.setEnabled(False)
        self.message.clear()

    def set_busy(self, busy):
        self.chat_input.setReadOnly(busy)
        self.category_input.setReadOnly(busy)
        for widget in (self.type_input, self.template_input, self.generate_button):
            widget.setEnabled(not busy)
        self.cancel_button.setEnabled(busy)
        if busy:
            self.clear_result()
            self.message.setText("正在生成英文回复，请稍候…")
        self.copy_button.setEnabled(not busy and bool(self.result_output.toPlainText()))

    def show_result(self, reply):
        self.result_output.setPlainText(reply)
        self.message.setText("生成完成，请核对内容后复制使用。")

    def show_error(self, message):
        self.clear_result()
        self.message.setText(message)

    def copy_reply(self):
        text = self.result_output.toPlainText()
        if self.copy_button.isEnabled() and text:
            QApplication.clipboard().setText(text)
            self.message.setText("英文回复已复制到剪贴板。")
