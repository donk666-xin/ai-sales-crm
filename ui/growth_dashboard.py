"""Growth homepage with ranked tables and immutable daily report history."""
import json
from decimal import Decimal
from PyQt6.QtCore import Qt,pyqtSignal
from PyQt6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,QPushButton,QCheckBox,QTabWidget,QTableWidget,QTableWidgetItem,QPlainTextEdit,QApplication
from domain.ad_performance import CURRENCIES,metric_text
class GrowthDashboardView(QWidget):
    refresh_requested=pyqtSignal()
    generate_requested=pyqtSignal()
    cancel_requested=pyqtSignal()
    history_selected=pyqtSignal()
    def __init__(self,parent=None):
        super().__init__(parent);layout=QVBoxLayout(self);toolbar=QHBoxLayout()
        toolbar.addWidget(QLabel("广告币种"));self.currency=QComboBox();self.currency.addItems(CURRENCIES);toolbar.addWidget(self.currency)
        self.auto=QCheckBox("本次运行自动日报");self.auto.setChecked(True);toolbar.addWidget(self.auto)
        self.refresh,self.generate,self.cancel,self.copy=[QPushButton(s) for s in ("刷新首页","生成今日日报 / 重试","取消生成","复制日报")]
        for button in (self.refresh,self.generate,self.cancel,self.copy):toolbar.addWidget(button)
        layout.addLayout(toolbar);self.summary=QLabel();self.summary.setWordWrap(True);layout.addWidget(self.summary)
        note=QLabel("热门产品/最佳广告按近30天咨询量；客户价值按累计实际成交金额。CRM币种未标记，请保持统一；广告与CRM成交不相加。ROI未扣商品成本。")
        note.setWordWrap(True);layout.addWidget(note)
        self.tables={};tabs=QTabWidget()
        for key,title,headers in (("popular","热门产品",["产品","咨询量","广告成交数","产品分析","客户画像"]),("best_ads","最佳广告",["广告","国家","产品","咨询量","花费","ROI"]),("valuable_customers","最高价值客户",["客户ID","客户","实际成交金额（CRM原币种）"]),("roi_ranking","ROI排名",["广告","国家","产品","花费","广告成交金额","ROI"])):
            table=QTableWidget(0,len(headers));table.setHorizontalHeaderLabels(headers);table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers);table.horizontalHeader().setStretchLastSection(True)
            tabs.addTab(table,title);self.tables[key]=table
        layout.addWidget(tabs,2)
        self.history=QComboBox();layout.addWidget(self.history)
        report_tabs=QTabWidget();self.report=QPlainTextEdit();self.report.setReadOnly(True);self.snapshot=QPlainTextEdit();self.snapshot.setReadOnly(True)
        report_tabs.addTab(self.report,"营销日报");report_tabs.addTab(self.snapshot,"生成时数据快照");layout.addWidget(report_tabs,3)
        self.message=QLabel();self.message.setWordWrap(True);self.message.setTextFormat(Qt.TextFormat.PlainText);layout.addWidget(self.message)
        self.refresh.clicked.connect(lambda:self.refresh_requested.emit());self.currency.currentIndexChanged.connect(lambda:self.refresh_requested.emit())
        self.generate.clicked.connect(lambda:self.generate_requested.emit());self.cancel.clicked.connect(lambda:self.cancel_requested.emit());self.history.currentIndexChanged.connect(lambda:self.history_selected.emit())
        self.copy.clicked.connect(lambda:QApplication.clipboard().setText(self.report.toPlainText()))
        self.set_busy(False);self.copy.setEnabled(False)
    def show_snapshot(self,s):
        self.summary.setText(f"今日新增客户 {s['new_customers']} · 今日CRM成交 {s['today_won']} / 金额 {s['today_crm_deal_amount']}（缺失金额{s['missing_deal_amount']}笔） · 今日广告花费 {s['currency']} {Decimal(s['today_ads']['spend_minor'])/100:.2f} · 产品 {s['product_total']} · 画像 {s['persona_total']}")
        for key,table in self.tables.items():
            rows=s[key];table.setRowCount(len(rows))
            for row,r in enumerate(rows):
                if key=="popular":values=[r["name"],r["inquiries"],r["deals"],"已分析" if r["analysis"] else "未分析","已生成" if r["personas"] else "未生成"]
                elif key=="valuable_customers":values=[r["id"],r["name"],r["deal_amount"]]
                elif key=="best_ads":values=[r["name"],r["country"],r["product_name"],r["inquiries"],f"{Decimal(r['spend_minor'])/100:.2f}",metric_text(r["metrics"]["ROI"],True)]
                else:values=[r["name"],r["country"],r["product_name"],f"{Decimal(r['spend_minor'])/100:.2f}",f"{Decimal(r['revenue_minor'])/100:.2f}",metric_text(r["metrics"]["ROI"],True)]
                for col,value in enumerate(values):table.setItem(row,col,QTableWidgetItem(str(value)))
            table.resizeColumnsToContents()
    def set_history(self,rows,selected=None):
        selected=selected if selected is not None else self.history.currentData();self.history.blockSignals(True);self.history.clear();self.history.addItem("选择历史日报",None)
        statuses={"complete":"已完成","pending":"生成中","failed":"失败/取消，可重试"}
        for row in rows:self.history.addItem(f"{row['date']} · {row['currency']} · {statuses[row['status']]}",row["id"])
        self.history.setCurrentIndex(max(0,self.history.findData(selected)));self.history.blockSignals(False)
    def show_report(self,row):
        self.snapshot.setPlainText(json.dumps(row["snapshot"],ensure_ascii=False,indent=2))
        if row["result"]:
            self.report.setPlainText(f"{row['date']} 营销日报 · {row['currency']}\n截至：{row['as_of']}\n模型：{row['model']}\n\n"+"\n\n".join(f"{k}：\n{v}" for k,v in row["result"].items()))
        else:self.report.setPlainText("此记录尚未生成成功。失败或取消后可手动重试；异常中断的任务5分钟后可恢复。")
        self.copy.setEnabled(bool(row["result"]))
    def clear_report(self):self.report.clear();self.snapshot.clear();self.copy.setEnabled(False)
    def set_busy(self,busy):
        self.generate.setEnabled(not busy);self.currency.setEnabled(not busy);self.cancel.setEnabled(busy)
