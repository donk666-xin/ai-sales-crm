"""Daily reminders and AI work plan; persistence stays in services."""
import json
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QPushButton, QCheckBox, QTabWidget, QTableWidget, QTableWidgetItem, QPlainTextEdit, QApplication)
from domain.ad_performance import CURRENCIES, metric_text
from domain.operations import SECTIONS


class OperationsView(QWidget):
    refresh_requested = pyqtSignal()
    generate_requested = pyqtSignal()
    cancel_requested = pyqtSignal()
    history_selected = pyqtSignal()
    edit_requested = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel("广告币种"))
        self.currency = QComboBox(); self.currency.addItems(CURRENCIES); toolbar.addWidget(self.currency)
        self.auto = QCheckBox("本次运行自动计划"); self.auto.setChecked(True); toolbar.addWidget(self.auto)
        self.refresh, self.generate, self.cancel, self.copy = [QPushButton(s) for s in
            ("刷新提醒", "生成今日计划 / 重试", "取消生成", "复制计划")]
        for button in (self.refresh, self.generate, self.cancel, self.copy): toolbar.addWidget(button)
        layout.addLayout(toolbar)
        self.summary = QLabel(); self.summary.setWordWrap(True); layout.addWidget(self.summary)
        self.note = QLabel("基础提醒无需密钥。客户按24小时/3天/7天分级，未记录联系按创建时间；排除成交、流失及无效客户。广告比较截至昨日的两个完整7天；缺少日期不代表零投放，ROI未扣商品成本。")
        self.note.setWordWrap(True); layout.addWidget(self.note)
        self.tabs = QTabWidget(); self.tables = {}
        for label, key in SECTIONS.items():
            headers = (["ID", "客户", "国家 / 类型", "状态", "未联系时间 / 依据", "级别", "建议动作"] if key in ("customers", "followups") else
                       ["ID", "产品" if key == "products" else "广告 / 产品 / 国家", "前7天ROI", "近7天ROI", "变化（百分点）", "录入天数（前/近）", "建议动作"])
            table = QTableWidget(0, len(headers)); table.setHorizontalHeaderLabels(headers)
            table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
            table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
            table.horizontalHeader().setStretchLastSection(True)
            table.setWordWrap(False)
            self.tables[key] = table; self.tabs.addTab(table, label)
        layout.addWidget(self.tabs, 2)
        self.open_customer = QPushButton("打开选中客户（编辑 / 记录跟进）")
        self.open_customer.clicked.connect(self.open_selected); layout.addWidget(self.open_customer)
        self.history = QComboBox(); layout.addWidget(self.history)
        report_tabs = QTabWidget()
        self.report = QPlainTextEdit(); self.report.setReadOnly(True)
        self.snapshot = QPlainTextEdit(); self.snapshot.setReadOnly(True)
        report_tabs.addTab(self.report, "AI今日工作计划"); report_tabs.addTab(self.snapshot, "生成时数据快照")
        layout.addWidget(report_tabs, 3)
        self.message = QLabel(); self.message.setWordWrap(True); self.message.setTextFormat(Qt.TextFormat.PlainText); layout.addWidget(self.message)
        self.refresh.clicked.connect(lambda: self.refresh_requested.emit())
        self.currency.currentIndexChanged.connect(lambda: self.refresh_requested.emit())
        self.generate.clicked.connect(lambda: self.generate_requested.emit())
        self.cancel.clicked.connect(lambda: self.cancel_requested.emit())
        self.history.currentIndexChanged.connect(lambda: self.history_selected.emit())
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(self.report.toPlainText()))
        self.set_busy(False); self.copy.setEnabled(False)

    def open_selected(self):
        table = self.tabs.currentWidget()
        if table not in (self.tables["customers"], self.tables["followups"]) or table.currentRow() < 0:
            self.message.setText("请先在重点客户或跟进对象中选择一位客户。")
            return
        self.edit_requested.emit(int(table.item(table.currentRow(), 0).text()))

    def show_snapshot(self, snapshot):
        counts = snapshot["counts"]
        self.summary.setText(f"{snapshot['date']} · 重点客户 {counts['customers']} · 待跟进 {counts['followups']} · 产品 {counts['products']} · 广告组 {counts['ads']} · {snapshot['currency']}\n广告对比：{snapshot['period_previous']} / {snapshot['period_recent']}。候选最多客户各30、产品20、广告30；AI每类最多10项。")
        for key, table in self.tables.items():
            table.setRowCount(len(snapshot[key]))
            for index, row in enumerate(snapshot[key]):
                if key in ("customers", "followups"):
                    hours = row["elapsed_hours"]
                    elapsed = "未知" if hours is None else f"{hours//24}天{hours%24}小时"
                    values = [row["id"], row["name"], f"{row['country']} / {row['customer_type']}", row["status"],
                              f"{elapsed} / {row['reference']}", row["level"], row["action"]]
                else:
                    values = [row["id"], row["name"] if key == "products" else f"{row['name']} / {row['product_name']} / {row['country']}",
                              metric_text(row["previous"]["metrics"]["ROI"], True), metric_text(row["recent"]["metrics"]["ROI"], True),
                              metric_text(row["roi_change_pp"]), f"{row['previous']['days_recorded']}/7 / {row['recent']['days_recorded']}/7", row["action"]]
                for column, value in enumerate(values):
                    item = QTableWidgetItem(str(value)); item.setToolTip(str(value)); table.setItem(index, column, item)
            table.resizeColumnsToContents()
            for column in range(table.columnCount()): table.setColumnWidth(column, min(table.columnWidth(column), 280))

    def set_history(self, rows, selected=None):
        selected = selected if selected is not None else self.history.currentData()
        self.history.blockSignals(True); self.history.clear(); self.history.addItem("选择历史运营计划", None)
        statuses = {"complete": "已完成", "pending": "生成中", "failed": "失败 / 取消，可重试"}
        for row in rows: self.history.addItem(f"{row['date']} · {row['currency']} · {statuses[row['status']]}", row["id"])
        self.history.setCurrentIndex(max(0, self.history.findData(selected))); self.history.blockSignals(False)

    def show_report(self, row):
        snapshot = row["snapshot"]
        self.snapshot.setPlainText(json.dumps(snapshot, ensure_ascii=False, indent=2))
        lines = [f"{row['date']} 运营计划 · {row['currency']}\n截至：{row['as_of']}\n模型：{row['model']}"]
        if row["result"]:
            for label, key in SECTIONS.items():
                names = {item["id"]: item["name"] for item in snapshot[key]}
                lines.append(f"\n{label}：")
                for task in row["result"][label]:
                    lines.append(f"• {names.get(task['id'], '历史对象')}（ID {task['id']}）\n  依据：{task['reason']}\n  动作：{task['action']}")
                if not row["result"][label]: lines.append("暂无建议任务。")
        else:
            lines.append("尚未生成成功；失败或取消后可手动重试，异常中断任务5分钟后可恢复。")
        self.report.setPlainText("\n".join(lines)); self.copy.setEnabled(bool(row["result"]))

    def clear_report(self):
        self.report.clear(); self.snapshot.clear(); self.copy.setEnabled(False)

    def set_busy(self, busy):
        self.generate.setEnabled(not busy); self.currency.setEnabled(not busy); self.cancel.setEnabled(busy)
