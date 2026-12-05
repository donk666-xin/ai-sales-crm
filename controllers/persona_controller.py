"""Nonblocking persona generation and explicit customer linking."""
import json
from PyQt6.QtCore import QObject, Qt
from domain.ai_analysis import AIError
from services.ai_client import AIClient
from services.product_service import ProductError
from services.customer_service import CustomerError
from services.persona_service import PersonaError

class PersonaController(QObject):
    def __init__(self, service, products, customers, ai_service, view):
        super().__init__(view)
        self.service, self.products, self.customers, self.ai_service, self.view = service, products, customers, ai_service, view
        self.client = AIClient(ai_service, self)
        self.pending = None
        for signal, method in ((view.refresh_requested, self.refresh), (view.filter_changed, self.reload_history), (view.analysis_requested, self.analyze), (view.cancel_requested, self.cancel), (view.history_selected, self.show_selected), (view.link_requested, self.link), (view.unlink_requested, self.unlink)):
            signal.connect(method)
        self.client.succeeded.connect(self.completed)
        self.client.failed.connect(view.show_error)
        self.client.finished.connect(self.finished)
        self.refresh()

    def error(self, exc):
        self.view.show_error(str(exc) if isinstance(exc, (AIError, ProductError, CustomerError, PersonaError)) else "画像操作失败，请检查数据库或配置后重试。")

    def refresh(self):
        if self.client.running: return
        try:
            self.view.set_choices(self.products.list_products(), self.customers.list_customers())
            self.reload_history()
        except Exception as exc:
            self.view.set_choices([], [])
            self.view.set_history([])
            self.error(exc)

    def reload_history(self, selected=None):
        try:
            records = self.service.list_history(self.view.products.currentData(), self.view.customer_filter.currentData())
            self.view.set_history(records, selected)
            self.show_selected()
        except Exception as exc:
            self.view.set_history([])
            self.error(exc)

    def show_selected(self):
        self.view.clear_detail()
        analysis_id = self.view.selected_id()
        if analysis_id is None: return
        try:
            record = self.service.get_analysis(analysis_id)
            customers = self.service.linked_customers(analysis_id)
            self.view.show_detail(record, customers)
        except Exception as exc: self.error(exc)

    def analyze(self):
        if self.client.running: return
        try:
            product_id = self.view.products.currentData()
            if product_id is None: raise PersonaError("请先选择具体产品，再生成画像。")
            product = self.products.get_product(product_id)
            prepared = self.ai_service.prepare_request(product)
            self.pending = (product.id, product.revision, json.loads(prepared.body)["model"])
            self.view.set_busy(True)
            self.client.start(prepared)
        except Exception as exc:
            self.pending = None
            self.view.set_busy(False)
            self.error(exc)

    def completed(self, result):
        try:
            product_id, revision, model = self.pending
            analysis_id = self.service.save_analysis(product_id, revision, result, model)
            self.view.customer_filter.blockSignals(True)
            self.view.customer_filter.setCurrentIndex(0)
            self.view.customer_filter.blockSignals(False)
            self.reload_history(analysis_id)
            self.view.message.setText("画像已新增到历史记录。可关联CRM客户；建议需要实际投放验证。")
        except Exception as exc: self.error(exc)

    def finished(self):
        self.pending = None
        self.view.set_busy(False)

    def cancel(self):
        self.client.cancel()
        self.view.message.setText("已取消，本次未新增历史。")

    def link(self):
        try:
            analysis_id, customer_id = self.view.selected_id(), self.view.customer_choice.currentData()
            if analysis_id is None or customer_id is None: raise PersonaError("请选择一条历史画像和一位CRM客户。")
            self.service.link_customer(analysis_id, customer_id)
            self.show_selected()
            self.view.message.setText("客户已关联，未修改客户资料。")
        except Exception as exc: self.error(exc)

    def unlink(self):
        try:
            analysis_id, item = self.view.selected_id(), self.view.linked.currentItem()
            if analysis_id is None or item is None: raise PersonaError("请选择需要解除的客户关联。")
            self.service.unlink_customer(analysis_id, item.data(Qt.ItemDataRole.UserRole))
            self.reload_history(analysis_id)
            self.view.message.setText("关联已解除。")
        except Exception as exc: self.error(exc)
