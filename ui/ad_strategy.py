"""Advertising advisory form, report viewer and saved plans."""
from decimal import Decimal
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,QComboBox,QLineEdit,QPushButton,QPlainTextEdit,QTableWidget,QTableWidgetItem,QAbstractItemView,QTabWidget,QApplication
from domain.ad_strategy import StrategyInput,CUSTOMER_TYPES,CURRENCIES,budget_to_minor

class AdStrategyView(QWidget):
    product_create_requested=pyqtSignal()
    generate_requested=pyqtSignal()
    cancel_requested=pyqtSignal()
    save_requested=pyqtSignal()
    refresh_requested=pyqtSignal()
    input_changed=pyqtSignal()
    history_selected=pyqtSignal()

    def __init__(self,parent=None):
        super().__init__(parent)
        layout=QVBoxLayout(self)
        notice=QLabel("AI辅助决策：填写全测试周期总预算；素材比例表示预算分配。不连接或操作Facebook账户。")
        notice.setWordWrap(True);layout.addWidget(notice)
        self.add_product=QPushButton("暂无可用产品，点击新增产品")
        self.add_product.clicked.connect(lambda:self.product_create_requested.emit());layout.addWidget(self.add_product)
        self.products=QComboBox();self.market=QLineEdit();self.market.setMaxLength(200)
        self.market.setPlaceholderText("例如：美国；以此处填写的市场为准")
        self.customer_type=QComboBox();self.customer_type.addItems(CUSTOMER_TYPES)
        self.currency=QComboBox();self.currency.addItems(CURRENCIES)
        self.budget=QLineEdit();self.budget.setPlaceholderText("总预算，例如100.00")
        form=QFormLayout();form.addRow("产品",self.products);form.addRow("目标市场",self.market)
        line=QHBoxLayout();line.addWidget(self.customer_type);line.addWidget(self.currency);line.addWidget(self.budget)
        form.addRow("客户类型 / 币种 / 总预算",line);layout.addLayout(form)
        actions=QHBoxLayout()
        self.generate,self.cancel,self.save,self.copy,self.refresh=[QPushButton(t) for t in ("生成营销方案","取消","保存方案","复制报告","刷新")]
        for widget in (self.generate,self.cancel,self.save,self.copy,self.refresh):actions.addWidget(widget)
        layout.addLayout(actions)
        self.message=QLabel();self.message.setTextFormat(Qt.TextFormat.PlainText);self.message.setWordWrap(True);layout.addWidget(self.message)
        tabs=QTabWidget();self.report=QPlainTextEdit();self.json_output=QPlainTextEdit()
        self.report.setReadOnly(True);self.json_output.setReadOnly(True)
        tabs.addTab(self.report,"营销方案报告");tabs.addTab(self.json_output,"结构化JSON / 历史输入")
        layout.addWidget(tabs,3)
        layout.addWidget(QLabel("已保存方案（按生成时产品版本保留）"))
        self.history=QTableWidget(0,4);self.history.setHorizontalHeaderLabels(["ID","产品","目标市场","保存时间（本地）"])
        self.history.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.history.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.history.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.history.horizontalHeader().setStretchLastSection(True);self.history.setMaximumHeight(160)
        layout.addWidget(self.history,1)
        for button,signal in ((self.generate,self.generate_requested),(self.cancel,self.cancel_requested),(self.save,self.save_requested),(self.refresh,self.refresh_requested)):
            button.clicked.connect(lambda checked=False,s=signal:s.emit())
        for combo in (self.products,self.customer_type,self.currency):combo.currentIndexChanged.connect(lambda:self.input_changed.emit())
        for edit in (self.market,self.budget):edit.textChanged.connect(lambda:self.input_changed.emit())
        self.history.itemSelectionChanged.connect(lambda:self.history_selected.emit())
        self.copy.clicked.connect(lambda:QApplication.clipboard().setText(self.report.toPlainText()))
        self.save.setEnabled(False);self.set_busy(False)

    def inputs(self):
        return StrategyInput(self.market.text().strip(),self.customer_type.currentText(),budget_to_minor(self.budget.text().strip()),self.currency.currentText()).validate()

    def set_products(self,products):
        self.add_product.setVisible(not products)
        selected=self.products.currentData();self.products.blockSignals(True);self.products.clear();self.products.addItem("请选择产品",None)
        for product in products:self.products.addItem(f"{product.name}（{product.id}）",product.id)
        self.products.setCurrentIndex(max(0,self.products.findData(selected)));self.products.blockSignals(False)

    def set_history(self,records):
        from datetime import timezone
        self.history.blockSignals(True);self.history.clearSelection();self.history.setRowCount(len(records))
        for row,record in enumerate(records):
            name=record["product_snapshot"]["name"]+("（已删除）" if record["product_id"] is None else "")
            created=record["created_time"].replace(tzinfo=timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
            for col,value in enumerate((record["id"],name,record["inputs"]["market"],created)):
                item=QTableWidgetItem(str(value));item.setData(Qt.ItemDataRole.UserRole,record["id"]);self.history.setItem(row,col,item)
        self.history.resizeColumnsToContents();self.history.blockSignals(False)

    def selected_id(self):
        rows=self.history.selectionModel().selectedRows()
        return self.history.item(rows[0].row(),0).data(Qt.ItemDataRole.UserRole) if rows else None

    def clear_report(self):
        self.report.clear();self.json_output.clear();self.copy.setEnabled(False);self.save.setEnabled(False)

    def set_busy(self,busy):
        for widget in (self.products,self.market,self.customer_type,self.currency,self.budget,self.generate,self.add_product,self.refresh,self.history):widget.setEnabled(not busy)
        self.cancel.setEnabled(busy);self.copy.setEnabled(not busy and bool(self.report.toPlainText()))
        if busy:self.save.setEnabled(False)

    def show_report(self,text,data,savable=False):
        import json
        self.report.setPlainText(text);self.json_output.setPlainText(json.dumps(data,ensure_ascii=False,indent=2))
        self.copy.setEnabled(True);self.save.setEnabled(savable)
