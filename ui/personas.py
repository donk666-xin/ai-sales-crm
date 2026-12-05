"""Audience analysis view. Database and AI operations live in services/controllers."""
import json
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QTableWidget, QTableWidgetItem, QAbstractItemView, QPlainTextEdit, QTabWidget, QListWidget, QListWidgetItem, QApplication

class PersonaView(QWidget):
    product_create_requested = pyqtSignal()
    refresh_requested = pyqtSignal()
    filter_changed = pyqtSignal()
    analysis_requested = pyqtSignal()
    cancel_requested = pyqtSignal()
    history_selected = pyqtSignal()
    link_requested = pyqtSignal()
    unlink_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        notice = QLabel("根据产品生成Facebook广告目标人群建议。AI仅接收产品名称、分类、价格区间、市场、特点、客户类型和关键词。\n建议是待验证的营销假设；关联CRM客户仅作业务参考，不改变客户资料。")
        notice.setWordWrap(True)
        layout.addWidget(notice)
        actions = QHBoxLayout()
        actions.addWidget(QLabel("产品"))
        self.products = QComboBox()
        self.products.setMinimumWidth(180)
        self.generate = QPushButton("AI生成画像并保存")
        self.cancel = QPushButton("取消")
        self.refresh = QPushButton("刷新")
        for widget in (self.products, self.generate, self.cancel, self.refresh): actions.addWidget(widget)
        layout.addLayout(actions)
        self.add_product = QPushButton("暂无可用产品，点击新增产品")
        self.add_product.clicked.connect(lambda: self.product_create_requested.emit())
        layout.addWidget(self.add_product)
        filters = QHBoxLayout()
        filters.addWidget(QLabel("按关联CRM客户筛选历史"))
        self.customer_filter = QComboBox()
        filters.addWidget(self.customer_filter, 1)
        layout.addLayout(filters)
        self.history = QTableWidget(0, 5)
        self.history.setHorizontalHeaderLabels(["记录ID", "产品", "产品版本", "时间（本地）", "模型"])
        self.history.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.history.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.history.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.history.horizontalHeader().setStretchLastSection(True)
        self.history.setMinimumHeight(130)
        layout.addWidget(self.history, 2)
        self.tabs = QTabWidget()
        self.result, self.snapshot = QPlainTextEdit(), QPlainTextEdit()
        self.result.setReadOnly(True)
        self.snapshot.setReadOnly(True)
        self.tabs.addTab(self.result, "结构化画像JSON")
        self.tabs.addTab(self.snapshot, "生成时产品快照")
        layout.addWidget(self.tabs, 3)
        self.copy = QPushButton("复制画像JSON")
        layout.addWidget(self.copy)
        links = QHBoxLayout()
        self.customer_choice = QComboBox()
        self.add_link, self.remove_link = QPushButton("关联CRM客户"), QPushButton("解除选中关联")
        links.addWidget(self.customer_choice, 1)
        links.addWidget(self.add_link)
        links.addWidget(self.remove_link)
        layout.addLayout(links)
        self.linked = QListWidget()
        self.linked.setMaximumHeight(75)
        layout.addWidget(self.linked)
        self.message = QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.generate.clicked.connect(lambda: self.analysis_requested.emit())
        self.cancel.clicked.connect(lambda: self.cancel_requested.emit())
        self.refresh.clicked.connect(lambda: self.refresh_requested.emit())
        self.products.currentIndexChanged.connect(lambda: self.filter_changed.emit())
        self.customer_filter.currentIndexChanged.connect(lambda: self.filter_changed.emit())
        self.history.itemSelectionChanged.connect(lambda: self.history_selected.emit())
        self.add_link.clicked.connect(lambda: self.link_requested.emit())
        self.remove_link.clicked.connect(lambda: self.unlink_requested.emit())
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(self.result.toPlainText()))
        self.set_busy(False)

    @staticmethod
    def _fill(combo, pairs, placeholder):
        selected = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(placeholder, None)
        for label, value in pairs: combo.addItem(label, value)
        index = combo.findData(selected)
        combo.setCurrentIndex(max(index, 0))
        combo.blockSignals(False)

    def set_choices(self, products, customers):
        self.add_product.setVisible(not products)
        self._fill(self.products, [(p.name + f"（{p.id}）", p.id) for p in products], "全部产品（查看历史）")
        pairs = [(c.name + f"（{c.id}）", c.id) for c in customers]
        self._fill(self.customer_filter, pairs, "全部关联情况")
        self._fill(self.customer_choice, pairs, "选择CRM客户")

    def set_history(self, records, selected=None):
        from datetime import timezone
        self.history.blockSignals(True)
        self.history.clearSelection()
        self.history.setRowCount(len(records))
        chosen = None
        for row, record in enumerate(records):
            name = record["product_snapshot"]["name"] + ("（产品已删除）" if record["product_id"] is None else "")
            local = record["created_time"].replace(tzinfo=timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
            for col, value in enumerate((record["id"], name, record["product_revision"], local, record["model"])):
                item = QTableWidgetItem(str(value))
                item.setData(Qt.ItemDataRole.UserRole, record["id"])
                self.history.setItem(row, col, item)
            if record["id"] == selected: chosen = row
        self.history.resizeColumnsToContents()
        if chosen is not None: self.history.selectRow(chosen)
        self.history.blockSignals(False)
        self.clear_detail()

    def selected_id(self):
        rows = self.history.selectionModel().selectedRows()
        return self.history.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole) if rows else None

    def clear_detail(self):
        self.result.clear()
        self.snapshot.clear()
        self.linked.clear()
        self.copy.setEnabled(False)

    def show_detail(self, record, customers):
        self.result.setPlainText(json.dumps(record["result"], ensure_ascii=False, indent=2))
        self.snapshot.setPlainText(json.dumps(record["product_snapshot"], ensure_ascii=False, indent=2))
        self.linked.clear()
        for customer in customers:
            item = QListWidgetItem(f"{customer['name']}（{customer['id']}）")
            item.setData(Qt.ItemDataRole.UserRole, customer["id"])
            self.linked.addItem(item)
        self.copy.setEnabled(True)

    def set_busy(self, busy):
        for widget in (self.products, self.customer_filter, self.customer_choice, self.generate, self.add_product, self.refresh, self.history, self.add_link, self.remove_link): widget.setEnabled(not busy)
        self.cancel.setEnabled(busy)
        self.copy.setEnabled(not busy and bool(self.result.toPlainText()))
        if busy: self.message.setText("正在生成，成功后自动新增历史记录…")

    def show_error(self, message):
        self.message.setText(message)
