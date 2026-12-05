"""AI analysis View: manual chat input, progress and read-only JSON output."""

import json

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from domain.ai_analysis import MAX_CHAT_CHARACTERS


class AIAnalysisDialog(QDialog):
    analysis_requested = pyqtSignal(str)
    cancel_requested = pyqtSignal()

    def __init__(self, customer, config_path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("AI 客户分析")
        self.resize(660, 700)
        layout = QVBoxLayout(self)
        identity = QLabel(f"客户：{customer.name}（ID：{customer.id}）")
        identity.setTextFormat(Qt.TextFormat.PlainText)
        identity.setWordWrap(True)
        layout.addWidget(identity)
        instructions = QLabel("粘贴该客户的聊天记录后开始分析。聊天文本将发送至配置的 AI 服务；结果供销售判断参考。")
        instructions.setWordWrap(True)
        layout.addWidget(instructions)
        configuration = QLabel(f"配置文件：{config_path}")
        configuration.setTextFormat(Qt.TextFormat.PlainText)
        configuration.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        configuration.setWordWrap(True)
        layout.addWidget(configuration)
        self.chat_input = QPlainTextEdit()
        self.chat_input.setPlaceholderText("例如：客户：我们经营零售门店，计划采购 500 件，预算 5000 美元，请提供批发报价。")
        layout.addWidget(self.chat_input, 1)
        self.counter = QLabel()
        layout.addWidget(self.counter)
        self.chat_input.textChanged.connect(self._input_changed)
        self.chat_input.textChanged.connect(self._clear_result)
        actions = QHBoxLayout()
        self.analyze_button = QPushButton("开始分析")
        self.cancel_button = QPushButton("取消分析")
        self.cancel_button.setEnabled(False)
        self.close_button = QPushButton("关闭")
        for button in (self.analyze_button, self.cancel_button, self.close_button):
            actions.addWidget(button)
        layout.addLayout(actions)
        self.message = QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        layout.addWidget(QLabel("分析结果（JSON）"))
        self.result_output = QPlainTextEdit()
        self.result_output.setReadOnly(True)
        layout.addWidget(self.result_output, 1)
        self.analyze_button.clicked.connect(lambda: self.analysis_requested.emit(self.chat_input.toPlainText()))
        self.cancel_button.clicked.connect(lambda: self.cancel_requested.emit())
        self.close_button.clicked.connect(self.reject)
        self._input_changed()

    def _input_changed(self):
        count = len(self.chat_input.toPlainText())
        self.counter.setText(f"{count} / {MAX_CHAT_CHARACTERS} 字符")

    def _clear_result(self):
        if hasattr(self, "result_output"):
            self.result_output.clear()
            self.message.clear()

    def set_busy(self, busy: bool):
        self.chat_input.setReadOnly(busy)
        self.analyze_button.setEnabled(not busy)
        self.cancel_button.setEnabled(busy)
        if busy:
            self.result_output.clear()
            self.message.setText("正在分析，请稍候…")

    def show_result(self, result):
        self.result_output.setPlainText(json.dumps(result, ensure_ascii=False, indent=2))
        self.message.setText("分析完成。结果尚未写入客户资料。")

    def show_error(self, message):
        self.result_output.clear()
        self.message.setText(message)
