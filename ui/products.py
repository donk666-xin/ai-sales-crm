"""Product views: Qt widgets only, no database access."""
from decimal import Decimal, InvalidOperation
import json
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QWidget, QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
    QPushButton, QLineEdit, QPlainTextEdit, QComboBox, QTableWidget, QTableWidgetItem,
    QAbstractItemView, QDialogButtonBox, QFileDialog, QApplication, QScrollArea)
from domain.products import PRODUCT_FIELDS, PRODUCT_TYPES, ProductDraft

class ProductListView(QWidget):
    add_requested = pyqtSignal()
    edit_requested = pyqtSignal()
    delete_requested = pyqtSignal()
    analyze_requested = pyqtSignal()
    detail_requested = pyqtSignal()
    refresh_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("AI Growth Engine · 产品智能分析"))
        actions = QHBoxLayout()
        for label, signal in (("新增产品", self.add_requested), ("编辑产品", self.edit_requested), ("删除产品", self.delete_requested), ("查看产品分析", self.detail_requested), ("AI分析", self.analyze_requested), ("刷新", self.refresh_requested)):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, s=signal: s.emit())
            actions.addWidget(button)
        layout.addLayout(actions)
        self.empty_hint = QLabel("暂无可用产品。请点击上方“新增产品”，保存后即可在画像、广告策略和广告录入中选择。")
        self.empty_hint.setWordWrap(True)
        layout.addWidget(self.empty_hint)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["ID", "产品名称", "分类", "价格区间", "目标市场", "分析状态"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)
        self.message = QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)

    def set_products(self, products):
        self.empty_hint.setVisible(not products)
        self.table.setRowCount(len(products))
        for row, product in enumerate(products):
            values = [str(product.id), product.name, product.category, product.price_range, product.target_market, "已分析" if product.analysis_json else "待分析"]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, product.id)
                self.table.setItem(row, column, item)
        self.table.resizeColumnsToContents()

    def selected_id(self):
        row = self.table.currentRow()
        return self.table.item(row, 0).data(Qt.ItemDataRole.UserRole) if row >= 0 else None

    def show_error(self, message):
        self.message.setText(message)

class ProductDialog(QDialog):
    save_requested = pyqtSignal(object)

    def __init__(self, product=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("编辑产品" if product else "新增产品")
        self.resize(640, 650)
        layout = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        form = QFormLayout(body)
        self.inputs = {}
        for key, label in PRODUCT_FIELDS.items():
            if key == "customer_type":
                widget = QComboBox()
                widget.addItems(PRODUCT_TYPES)
                widget.setCurrentText(product.customer_type if product else "B端和C端客户")
            elif key in ("features", "notes"):
                widget = QPlainTextEdit(getattr(product, key) if product else "")
                widget.setMaximumHeight(85)
            else:
                widget = QLineEdit(getattr(product, key) if product else "")
                widget.setMaxLength(1000 if key == "image_path" else 500)
            self.inputs[key] = widget
            if key == "image_path":
                line = QHBoxLayout()
                line.addWidget(widget)
                choose = QPushButton("选择图片")
                choose.clicked.connect(self.choose_image)
                line.addWidget(choose)
                form.addRow(label, line)
            else:
                form.addRow(label, widget)
        self.cost = QLineEdit(str(product.cost) if product and product.cost is not None else "")
        self.cost.setPlaceholderText("可留空，最多两位小数；币种与价格区间一致")
        form.addRow("成本", self.cost)
        scroll.setWidget(body)
        layout.addWidget(scroll)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.message)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("保存")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.submit)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def choose_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择产品图片", "", "图片 (*.png *.jpg *.jpeg *.webp *.bmp)")
        if path:
            self.inputs["image_path"].setText(path)

    def submit(self):
        values = {}
        for key, widget in self.inputs.items():
            values[key] = widget.currentText() if isinstance(widget, QComboBox) else widget.toPlainText() if isinstance(widget, QPlainTextEdit) else widget.text()
        try:
            values["cost"] = Decimal(self.cost.text().strip()) if self.cost.text().strip() else None
        except InvalidOperation:
            self.message.setText("成本请输入有效数字。")
            return
        self.save_requested.emit(ProductDraft(**values))

class ProductAnalysisDialog(QDialog):
    analysis_requested = pyqtSignal()
    cancel_requested = pyqtSignal()

    def __init__(self, product, config_path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("产品智能分析")
        self.resize(720, 720)
        layout = QVBoxLayout(self)
        info = QPlainTextEdit()
        info.setReadOnly(True)
        info.setPlainText("\n".join(f"{label}：{getattr(product, key)}" for key, label in PRODUCT_FIELDS.items()) + f"\n成本：{product.cost if product.cost is not None else '未填写'}")
        info.setMaximumHeight(200)
        layout.addWidget(info)
        notice = QLabel(f"点击开始分析会将产品文字资料（含成本和备注）发送到配置的AI服务，不上传图片。建议需人工验证。\n配置：{config_path}")
        notice.setTextFormat(Qt.TextFormat.PlainText)
        notice.setWordWrap(True)
        layout.addWidget(notice)
        actions = QHBoxLayout()
        self.start_button, self.cancel_button, self.copy_button = QPushButton("开始分析"), QPushButton("取消"), QPushButton("复制结果")
        for button in (self.start_button, self.cancel_button, self.copy_button):
            actions.addWidget(button)
        layout.addLayout(actions)
        self.message = QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        layout.addWidget(self.result)
        self.start_button.clicked.connect(lambda: self.analysis_requested.emit())
        self.cancel_button.clicked.connect(lambda: self.cancel_requested.emit())
        self.copy_button.clicked.connect(lambda: QApplication.clipboard().setText(self.result.toPlainText()))
        self.set_busy(False)
        if product.analysis_json:
            self.show_result(json.loads(product.analysis_json))
            self.message.setText(f"已保存的最近分析 · {product.analyzed_time} UTC")

    def set_busy(self, busy):
        self.start_button.setEnabled(not busy)
        self.cancel_button.setEnabled(busy)
        self.copy_button.setEnabled(not busy and bool(self.result.toPlainText()))
        if busy:
            self.result.clear()
            self.message.setText("正在分析…")

    def show_result(self, result):
        self.result.setPlainText("\n\n".join(f"{key}\n{value}" for key, value in result.items()))
        self.copy_button.setEnabled(True)
        self.message.setText("分析已保存。")

    def show_error(self, message):
        self.result.clear()
        self.copy_button.setEnabled(False)
        self.message.setText(message)
