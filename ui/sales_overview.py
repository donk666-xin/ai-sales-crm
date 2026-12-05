"""Dashboard View for metrics, reminder actions and dimension tables."""

from datetime import datetime

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView,
    QLabel, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from domain.customers import display_time
from domain.sales import REMINDER_LEVELS, SalesSnapshot


class SalesOverview(QWidget):
    refresh_requested = pyqtSignal()
    contact_requested = pyqtSignal(int)
    edit_requested = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.snapshot = None
        self.visible_reminders = []
        layout = QVBoxLayout(self)
        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel("累计概览 · 当前账号可见客户"))
        toolbar.addStretch()
        self.refresh_button = QPushButton("刷新统计与提醒")
        toolbar.addWidget(self.refresh_button)
        layout.addLayout(toolbar)
        cards = QGridLayout()
        self.metric_labels = {}
        for index, (key, title) in enumerate((
            ("total", "客户总数"), ("wholesale", "B端数量"), ("retail", "C端数量"),
            ("won", "成交数量"), ("deal_amount", "成交金额"), ("conversion_rate", "转化率"),
        )):
            box = QGroupBox(title)
            box_layout = QVBoxLayout(box)
            value = QLabel("—")
            font = value.font()
            font.setPointSize(18)
            font.setBold(True)
            value.setFont(font)
            box_layout.addWidget(value)
            self.metric_labels[key] = value
            cards.addWidget(box, index // 3, index % 3)
        layout.addLayout(cards)
        self.data_note = QLabel()
        self.data_note.setWordWrap(True)
        layout.addWidget(self.data_note)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        reminder_page = QWidget()
        reminder_layout = QVBoxLayout(reminder_page)
        row = QHBoxLayout()
        self.level_input = QComboBox()
        self.level_input.addItem("全部提醒", "")
        for level in REMINDER_LEVELS:
            self.level_input.addItem(level, level)
        self.contact_button = QPushButton("记录现在已联系")
        self.edit_button = QPushButton("打开客户 / 编辑")
        self.reminder_summary = QLabel()
        row.addWidget(self.level_input)
        row.addWidget(self.contact_button)
        row.addWidget(self.edit_button)
        row.addStretch()
        reminder_layout.addLayout(row)
        reminder_layout.addWidget(self.reminder_summary)
        self.reminder_table = self._table(("级别", "ID", "客户", "WhatsApp", "客户状态", "未联系时长", "计时起点（本地）", "依据"))
        self.reminder_table.setMinimumHeight(160)
        reminder_layout.addWidget(self.reminder_table)
        note = QLabel("≥24小时：提醒；≥3天：重点提醒；≥7天：沉睡。未联系过则从创建时间起算。成交、流失和无效客户不提醒。")
        note.setWordWrap(True)
        reminder_layout.addWidget(note)
        self.tabs.addTab(reminder_page, "跟进提醒")
        month_page = QWidget()
        month_layout = QVBoxLayout(month_page)
        month_toolbar = QHBoxLayout()
        month_toolbar.addWidget(QLabel("统计年份"))
        self.year_input = QSpinBox()
        self.year_input.setRange(1900, 9999)
        self.year_input.setValue(datetime.now().year)
        month_toolbar.addWidget(self.year_input)
        month_toolbar.addStretch()
        month_layout.addLayout(month_toolbar)
        month_note = QLabel("新增按创建月份，成交按成交月份（本地时间）；仅统计当前仍为成交状态的客户。")
        month_note.setWordWrap(True)
        month_layout.addWidget(month_note)
        self.month_table = self._table(("月份", "新增客户", "新增B端", "新增C端", "成交数量", "成交金额", "金额待补录"))
        month_layout.addWidget(self.month_table)
        self.tabs.addTab(month_page, "月份统计")
        headers = ("分组", "客户数", "B端", "C端", "成交数", "成交金额", "转化率", "金额待补录")
        self.country_table = self._table(headers)
        self.source_table = self._table(headers)
        self.tabs.addTab(self.country_table, "国家统计")
        self.tabs.addTab(self.source_table, "客户来源统计")
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.message)
        self.refresh_button.clicked.connect(lambda: self.refresh_requested.emit())
        self.year_input.valueChanged.connect(lambda value: self.refresh_requested.emit())
        self.level_input.currentIndexChanged.connect(self._render_reminders)
        self.reminder_table.itemSelectionChanged.connect(self._update_actions)
        self.contact_button.clicked.connect(lambda: self._emit_selected(self.contact_requested))
        self.edit_button.clicked.connect(lambda: self._emit_selected(self.edit_requested))
        self.reminder_table.doubleClicked.connect(lambda index: self._emit_selected(self.edit_requested))
        self._update_actions()

    @staticmethod
    def _table(headers):
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setAlternatingRowColors(True)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setStretchLastSection(True)
        return table

    @staticmethod
    def _fill(table, rows):
        table.setRowCount(0)
        table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            for column, value in enumerate(row):
                table.setItem(index, column, QTableWidgetItem(str(value)))

    def selected_id(self):
        rows = self.reminder_table.selectionModel().selectedRows()
        cell = self.reminder_table.item(rows[0].row(), 0) if rows else None
        return cell.data(Qt.ItemDataRole.UserRole) if cell else None

    def _emit_selected(self, signal):
        customer_id = self.selected_id()
        if customer_id is not None:
            signal.emit(customer_id)

    def _update_actions(self):
        enabled = self.selected_id() is not None
        self.contact_button.setEnabled(enabled)
        self.edit_button.setEnabled(enabled)

    def _render_reminders(self, *_):
        selected = self.selected_id()
        all_reminders = self.snapshot.reminders if self.snapshot else ()
        level = self.level_input.currentData()
        self.visible_reminders = [item for item in all_reminders if not level or item.level == level]
        rows = []
        for item in self.visible_reminders:
            days, remainder = divmod(int(item.elapsed.total_seconds()), 86400)
            rows.append((item.level, item.customer.id, item.customer.name, item.customer.whatsapp, item.customer.status,
                         f"{days}天 {remainder // 3600}小时", display_time(item.reference_time),
                         "最后联系" if item.customer.last_contact_time else "创建时间（从未联系）"))
        self._fill(self.reminder_table, rows)
        colors = {"提醒": "#9C6400", "重点提醒": "#C04416", "沉睡客户": "#9C1C30"}
        for row, item in enumerate(self.visible_reminders):
            cell = self.reminder_table.item(row, 0)
            cell.setData(Qt.ItemDataRole.UserRole, item.customer.id)
            cell.setForeground(QColor(colors[item.level]))
            if item.customer.id == selected:
                self.reminder_table.selectRow(row)
        self.reminder_summary.setText(" · ".join(f"{level} {sum(item.level == level for item in all_reminders)}" for level in REMINDER_LEVELS))
        self.tabs.setTabText(0, f"跟进提醒（{len(all_reminders)}）")
        self._update_actions()

    def show_snapshot(self, snapshot: SalesSnapshot):
        self.snapshot = snapshot
        metrics = snapshot.metrics
        for key, label in self.metric_labels.items():
            value = getattr(metrics, key)
            label.setText(f"{value:.2f}%" if key == "conversion_rate" else f"{value:.2f}" if key == "deal_amount" else str(value))
        self.data_note.setText(
            f"转化率 = 成交客户 / 全部客户（含无效客户）；金额为已填写的实际成交金额，统一币种。\n"
            f"成交金额待补录：{metrics.missing_deal_amount} 位；成交时间待补录：{metrics.missing_closed_time} 位（不计入月份成交统计）。"
        )
        self._render_reminders()
        self._fill(self.month_table, [(row.month, row.new_customers, row.new_wholesale, row.new_retail, row.won,
                                      f"{row.deal_amount:.2f}", row.missing_deal_amount) for row in snapshot.monthly])
        for table, groups in ((self.country_table, snapshot.countries), (self.source_table, snapshot.sources)):
            self._fill(table, [(row.name, row.metrics.total, row.metrics.wholesale, row.metrics.retail, row.metrics.won,
                               f"{row.metrics.deal_amount:.2f}", f"{row.metrics.conversion_rate:.2f}%", row.metrics.missing_deal_amount) for row in groups])
        self.message.setText(f"更新于 {display_time(snapshot.generated_time)} · 应用运行期间每 60 秒刷新；年份仅影响月份统计。")

    def show_error(self, message):
        self.snapshot = None
        for label in self.metric_labels.values():
            label.setText("—")
        self.data_note.setText("统计暂不可用")
        self._render_reminders()
        for table in (self.month_table, self.country_table, self.source_table):
            table.setRowCount(0)
        self.message.setText(message)
