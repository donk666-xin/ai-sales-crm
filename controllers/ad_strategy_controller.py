"""Generate a draft, explicitly save it, and reopen historical reports."""
import json
from uuid import uuid4
from dataclasses import asdict
from PyQt6.QtCore import QObject
from domain.ai_analysis import AIError
from domain.ad_strategy import validate_strategy,render_report
from services.product_service import ProductError
from services.ad_strategy_service import StrategyError
from services.ai_client import AIClient

class AdStrategyController(QObject):
    def __init__(self,service,products,ai_service,view):
        super().__init__(view)
        self.service,self.products,self.ai_service,self.view=service,products,ai_service,view
        self.client=AIClient(ai_service,self);self.context=None;self.draft=None
        for signal,method in ((view.generate_requested,self.generate),(view.cancel_requested,self.cancel),(view.save_requested,self.save),(view.refresh_requested,self.refresh),(view.input_changed,self.invalidate),(view.history_selected,self.show_history)):
            signal.connect(method)
        self.client.succeeded.connect(self.completed);self.client.failed.connect(self.failed);self.client.finished.connect(self.finished)
        self.refresh()

    def error(self,exc):
        self.view.message.setText(str(exc) if isinstance(exc,(AIError,ProductError,StrategyError)) else "方案操作失败，请检查数据库或AI配置后重试。")

    def invalidate(self):
        self.context=None;self.draft=None;self.view.clear_report()

    def on_show(self):
        # Switching tabs must not discard a generated, unsaved draft.
        if self.draft is None and not self.client.running:
            self.refresh()

    def refresh(self):
        if self.client.running:return
        self.invalidate()
        try:self.view.set_products(self.products.list_products());self.view.set_history(self.service.list_plans())
        except Exception as exc:self.view.set_products([]);self.view.set_history([]);self.error(exc)

    def generate(self):
        if self.client.running:return
        self.invalidate()
        try:
            product_id=self.view.products.currentData()
            if product_id is None:raise StrategyError("请选择一个产品。")
            product=self.products.get_product(product_id);inputs=self.view.inputs()
            prepared=self.ai_service.prepare_request(product,inputs)
            self.context=(product,inputs,json.loads(prepared.body)["model"],str(uuid4()))
            self.view.set_busy(True);self.view.message.setText("正在生成，完成后可点击保存方案…")
            self.client.start(prepared)
        except Exception as exc:self.invalidate();self.view.set_busy(False);self.error(exc)

    def completed(self,result):
        try:
            product,inputs,model,request_id=self.context
            current=self.products.get_product(product.id)
            if current.revision!=product.revision:raise StrategyError("产品已修改，请重新生成方案。")
            self.draft=validate_strategy(json.dumps(result,ensure_ascii=False),inputs)
            self.view.show_report(render_report(product.name,inputs,self.draft),{"inputs":asdict(inputs),"result":self.draft},True)
            self.view.message.setText("报告已生成，尚未保存。请检查后点击“保存方案”。")
        except Exception as exc:self.invalidate();self.error(exc)

    def failed(self,message):
        self.invalidate();self.view.message.setText(message)

    def finished(self):self.view.set_busy(False)

    def cancel(self):
        self.client.cancel();self.invalidate();self.view.message.setText("已取消，没有保存方案。")

    def save(self):
        if self.client.running or self.draft is None or self.context is None:return
        try:
            product,inputs,model,request_id=self.context
            plan_id=self.service.save_plan(product.id,product.revision,inputs,self.draft,model,request_id)
            self.view.set_history(self.service.list_plans());self.view.save.setEnabled(False)
            self.draft=None;self.context=None;self.view.message.setText(f"方案已保存，记录ID：{plan_id}。")
        except Exception as exc:self.error(exc)

    def show_history(self):
        plan_id=self.view.selected_id()
        self.invalidate()
        if plan_id is None:return
        try:
            row=self.service.get_plan(plan_id)
            self.view.show_report(row["report_text"],{"inputs":row["inputs"],"result":row["result"],"product_snapshot":row["product_snapshot"],"model":row["model"]})
            self.view.message.setText(f"已保存方案 #{plan_id} · 产品版本 {row['product_revision']}")
        except Exception as exc:self.error(exc)
