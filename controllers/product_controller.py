"""Product CRUD and cancellable AI workflows."""
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QMessageBox
from domain.ai_analysis import AIError
from services.product_service import ProductError
from services.ai_client import AIClient
from ui.products import ProductDialog, ProductAnalysisDialog

class ProductAnalysisController(QObject):
    def __init__(self, service, ai_service, product, view):
        super().__init__(view)
        self.service, self.ai_service, self.product, self.view = service, ai_service, product, view
        self.client = AIClient(ai_service, self)
        view.analysis_requested.connect(self.analyze)
        view.cancel_requested.connect(self.cancel)
        view.finished.connect(lambda _: self.client.cancel())
        self.client.succeeded.connect(self.completed)
        self.client.failed.connect(view.show_error)
        self.client.finished.connect(lambda: view.set_busy(False))

    def analyze(self):
        if self.client.running:
            return
        try:
            current = self.service.get_product(self.product.id)
            if current.revision != self.product.revision:
                raise ProductError("产品已更新，请关闭并重新打开分析窗口。")
            prepared = self.ai_service.prepare_request(current)
            self.view.set_busy(True)
            self.client.start(prepared)
        except Exception as exc:
            self.view.set_busy(False)
            self.view.show_error(str(exc) if isinstance(exc, (ProductError, AIError)) else "无法开始分析，请检查配置或数据库。")

    def completed(self, result):
        try:
            self.service.save_analysis(self.product.id, self.product.revision, result)
            self.view.show_result(result)
        except Exception as exc:
            self.view.show_error(str(exc) if isinstance(exc, (ProductError, AIError)) else "保存分析失败，请检查数据库。")

    def cancel(self):
        self.client.cancel()
        self.view.show_error("分析已取消。")

class ProductController(QObject):
    products_changed = pyqtSignal()
    def __init__(self, service, ai_service, view):
        super().__init__(view)
        self.service, self.ai_service, self.view = service, ai_service, view
        for signal, method in ((view.add_requested, self.add), (view.edit_requested, self.edit), (view.delete_requested, self.delete), (view.analyze_requested, self.analysis), (view.detail_requested, self.analysis), (view.refresh_requested, self.refresh)):
            signal.connect(method)
        self.refresh()

    def error(self, exc, label=None):
        message = str(exc) if isinstance(exc, (ProductError, AIError)) else "产品操作失败，请检查数据库或配置。"
        if label is not None:
            label.setText(message)
        else:
            self.view.show_error(message)

    def refresh(self):
        try:
            self.view.set_products(self.service.list_products())
        except Exception as exc:
            self.view.set_products([])
            self.error(exc)

    def selected(self):
        product_id = self.view.selected_id()
        if product_id is None:
            raise ProductError("请先选择一个产品。")
        return self.service.get_product(product_id)

    def editor(self, product=None):
        dialog = ProductDialog(product, self.view)
        def save(draft):
            try:
                if product is None:
                    self.service.create_product(draft)
                else:
                    self.service.update_product(product.id, product.revision, draft)
                dialog.accept()
                self.refresh()
                self.products_changed.emit()
                self.view.show_error("产品已保存；更新资料后需要重新分析。")
            except Exception as exc:
                self.error(exc, dialog.message)
        dialog.save_requested.connect(save)
        dialog.exec()
        dialog.deleteLater()

    def add(self):
        self.editor()

    def edit(self):
        try:
            self.editor(self.selected())
        except Exception as exc:
            self.error(exc)

    def delete(self):
        try:
            product = self.selected()
            if QMessageBox.question(self.view, "删除产品", "确认删除选中的产品及其分析结果？", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
                self.service.delete_product(product.id)
                self.refresh()
                self.products_changed.emit()
        except Exception as exc:
            self.error(exc)

    def analysis(self):
        try:
            product = self.selected()
            dialog = ProductAnalysisDialog(product, self.ai_service.config_path, self.view)
            dialog.controller = ProductAnalysisController(self.service, self.ai_service, product, dialog)
            dialog.exec()
            dialog.deleteLater()
            self.refresh()
        except Exception as exc:
            self.error(exc)
