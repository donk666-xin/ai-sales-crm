"""Manual ad entry, calculated metrics and Dashboard ranking views."""
from datetime import date
from decimal import Decimal
import json
from PyQt6.QtCore import Qt,QDate,pyqtSignal
from PyQt6.QtWidgets import QWidget,QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,QComboBox,QDateEdit,QLineEdit,QSpinBox,QPushButton,QTableWidget,QTableWidgetItem,QAbstractItemView,QDialogButtonBox,QPlainTextEdit
from domain.ad_performance import PerformanceDraft,CURRENCIES,METRIC_NOTE,metric_text,METRIC_LABELS

class AdPerformanceView(QWidget):
    refresh_requested=pyqtSignal()
    add_requested=pyqtSignal()
    edit_requested=pyqtSignal()
    delete_requested=pyqtSignal()
    analyze_requested=pyqtSignal()

    def __init__(self,parent=None,ranking=False):
        super().__init__(parent);self.ranking=ranking
        layout=QVBoxLayout(self);filters=QHBoxLayout()
        self.start,self.end=QDateEdit(),QDateEdit()
        today=QDate.currentDate();self.start.setDate(QDate(today.year(),today.month(),1));self.end.setDate(today)
        for widget in (self.start,self.end):widget.setCalendarPopup(True);widget.setDisplayFormat("yyyy-MM-dd")
        self.currency=QComboBox();self.currency.addItems(CURRENCIES)
        for label,widget in (("开始",self.start),("结束",self.end),("币种",self.currency)):filters.addWidget(QLabel(label));filters.addWidget(widget)
        refresh=QPushButton("刷新排名" if ranking else "查询 / 刷新");refresh.clicked.connect(lambda:self.refresh_requested.emit());filters.addWidget(refresh)
        layout.addLayout(filters)
        if not ranking:
            actions=QHBoxLayout()
            for label,signal in (("新增数据",self.add_requested),("编辑数据",self.edit_requested),("删除数据",self.delete_requested),("AI优化建议",self.analyze_requested)):
                button=QPushButton(label);button.clicked.connect(lambda checked=False,s=signal:s.emit());actions.addWidget(button)
            layout.addLayout(actions)
        note=QLabel(("按ROI降序，同一录入者+广告名称+国家+产品汇总；零花费排末尾。小样本排名需谨慎。\n" if ranking else "手动录入每日数据，不自动同步Facebook；成交数据不会改写CRM销售统计。\n")+METRIC_NOTE)
        note.setWordWrap(True);layout.addWidget(note)
        headers=(["排名","广告名称","国家","产品","录入者"] if ranking else ["ID","广告名称","日期","国家","产品"])+["花费","展示次数","点击次数","咨询数量","成交数量","成交金额",*METRIC_LABELS]
        self.table=QTableWidget(0,len(headers));self.table.setHorizontalHeaderLabels(headers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection);self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table,1)
        self.message=QLabel();self.message.setWordWrap(True);self.message.setTextFormat(Qt.TextFormat.PlainText);layout.addWidget(self.message)

    def filters(self):return self.start.date().toPyDate(),self.end.date().toPyDate(),self.currency.currentText()

    def set_rows(self,rows):
        self.table.setRowCount(len(rows))
        for row,record in enumerate(rows):
            prefix=[row+1,record["name"],record["country"],record["product_name"],record["owner_id"]] if self.ranking else [record["id"],record["name"],record["report_date"].isoformat(),record["country"],record["product_name"]]
            values=prefix+[f"{Decimal(record['spend_minor'])/100:.2f}",record["impressions"],record["clicks"],record["inquiries"],record["deals"],f"{Decimal(record['revenue_minor'])/100:.2f}"]+[metric_text(record["metrics"][key],key in ("CTR","ROI")) for key in METRIC_LABELS]
            for column,value in enumerate(values):
                item=QTableWidgetItem(str(value));item.setData(Qt.ItemDataRole.UserRole,record.get("id"));self.table.setItem(row,column,item)
        self.table.resizeColumnsToContents()
        self.message.setText(f"共 {len(rows)} 条 · 金额单位：{self.currency.currentText()}")

    def selected_id(self):
        rows=self.table.selectionModel().selectedRows()
        return self.table.item(rows[0].row(),0).data(Qt.ItemDataRole.UserRole) if rows else None

class AdPerformanceDialog(QDialog):
    save_requested=pyqtSignal(object)
    def __init__(self,products,row=None,parent=None):
        super().__init__(parent);self.setWindowTitle("编辑广告数据" if row else "新增广告数据");self.resize(530,520)
        layout=QVBoxLayout(self);form=QFormLayout();self.name=QLineEdit(row["name"] if row else "");self.name.setMaxLength(200)
        self.date=QDateEdit();self.date.setCalendarPopup(True);self.date.setDisplayFormat("yyyy-MM-dd")
        day=row["report_date"] if row else date.today();self.date.setDate(QDate(day.year,day.month,day.day));self.date.setMaximumDate(QDate.currentDate())
        self.country=QLineEdit(row["country"] if row else "");self.country.setMaxLength(200)
        self.product=QComboBox();self.product.addItem("请选择产品" if products or row else "暂无产品，请先在产品管理新增",None)
        for product in products:self.product.addItem(f"{product.name}（{product.id}）",product.id)
        if row:
            index=self.product.findData(row["product_original_id"])
            if row["product_id"] is None and index>=0:
                self.product.removeItem(index);index=-1
            if index<0:self.product.addItem(row["product_name"]+"（历史产品）",row["product_original_id"]);index=self.product.count()-1
            self.product.setCurrentIndex(index)
        self.currency=QComboBox();self.currency.addItems(CURRENCIES);self.currency.setCurrentText(row["currency"] if row else "USD")
        self.spend=QLineEdit(str(Decimal(row["spend_minor"])/100) if row else "0")
        self.revenue=QLineEdit(str(Decimal(row["revenue_minor"])/100) if row else "0")
        self.counts={}
        for key in ("impressions","clicks","inquiries","deals"):
            widget=QSpinBox();widget.setRange(0,2147483647);widget.setValue(row[key] if row else 0);self.counts[key]=widget
        for label,widget in (("广告名称",self.name),("日期",self.date),("国家",self.country),("产品",self.product),("币种",self.currency),("花费",self.spend),("展示次数",self.counts["impressions"]),("点击次数",self.counts["clicks"]),("咨询数量",self.counts["inquiries"]),("成交数量",self.counts["deals"]),("成交金额",self.revenue)):form.addRow(label,widget)
        layout.addLayout(form)
        self.message=QLabel();self.message.setWordWrap(True);self.message.setTextFormat(Qt.TextFormat.PlainText);layout.addWidget(self.message)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("保存");buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.submit);buttons.rejected.connect(self.reject);layout.addWidget(buttons)

    def submit(self):
        self.save_requested.emit(PerformanceDraft(self.name.text(),self.date.date().toPyDate(),self.country.text(),self.product.currentData(),self.spend.text(),**{key:widget.value() for key,widget in self.counts.items()},revenue=self.revenue.text(),currency=self.currency.currentText()))

class AdPerformanceAnalysisDialog(QDialog):
    analyze_requested=pyqtSignal()
    cancel_requested=pyqtSignal()
    def __init__(self,row,parent=None):
        super().__init__(parent);self.setWindowTitle("广告数据AI优化建议");self.resize(750,650)
        layout=QVBoxLayout(self)
        summary=QPlainTextEdit();summary.setReadOnly(True);summary.setMaximumHeight(200)
        text=f"{row['name']} · {row['report_date']} · {row['country']} · {row['product_name']}\n币种：{row['currency']}\n花费：{Decimal(row['spend_minor'])/100:.2f}；成交金额：{Decimal(row['revenue_minor'])/100:.2f}\n展示：{row['impressions']}；点击：{row['clicks']}；咨询：{row['inquiries']}；成交：{row['deals']}\n"
        summary.setPlainText(text+"；".join(f"{key}：{metric_text(value,key in ('CTR','ROI'))}" for key,value in row["metrics"].items())+"\n"+METRIC_NOTE)
        layout.addWidget(summary)
        notice=QLabel("将当前这条手动广告数据及指标发送至配置的AI服务，生成待验证的优化建议。")
        notice.setWordWrap(True);layout.addWidget(notice)
        actions=QHBoxLayout();self.start,self.cancel=QPushButton("开始分析"),QPushButton("取消")
        actions.addWidget(self.start);actions.addWidget(self.cancel);layout.addLayout(actions)
        self.message=QLabel();self.message.setWordWrap(True);self.message.setTextFormat(Qt.TextFormat.PlainText);layout.addWidget(self.message)
        self.result=QPlainTextEdit();self.result.setReadOnly(True);layout.addWidget(self.result)
        self.start.clicked.connect(lambda:self.analyze_requested.emit());self.cancel.clicked.connect(lambda:self.cancel_requested.emit());self.set_busy(False)
        if row["analysis_json"]:self.show_result(json.loads(row["analysis_json"]));self.message.setText("已保存的最近分析；修改数据后需要重新分析。")

    def set_busy(self,busy):
        self.start.setEnabled(not busy);self.cancel.setEnabled(busy)
        if busy:self.result.clear();self.message.setText("正在分析…")

    def show_result(self,result):self.result.setPlainText("\n\n".join(f"{k}\n{v}" for k,v in result.items()));self.message.setText("建议已保存，仅供辅助判断。")
    def show_error(self,message):self.result.clear();self.message.setText(message)
