"""Manual data and ranking orchestration; reusable asynchronous AI client."""
from PyQt6.QtCore import QObject,QTimer,pyqtSignal
from PyQt6.QtWidgets import QMessageBox
from domain.ad_performance import PerformanceError
from domain.ai_analysis import AIError
from services.product_service import ProductError
from services.ai_client import AIClient
from ui.ad_performance import AdPerformanceDialog,AdPerformanceAnalysisDialog

def error_text(exc):
    return str(exc) if isinstance(exc,(PerformanceError,AIError,ProductError)) else "广告数据操作失败，请检查数据库或配置。"

class AdRankingController(QObject):
    def __init__(self,service,view):
        super().__init__(view);self.service,self.view=service,view
        view.refresh_requested.connect(self.refresh)
        self.timer=QTimer(self);self.timer.setInterval(60000);self.timer.timeout.connect(self.refresh);self.timer.start();self.refresh()
    def refresh(self):
        try:self.view.set_rows(self.service.ranking(*self.view.filters()))
        except Exception as exc:self.view.set_rows([]);self.view.message.setText(error_text(exc))

class AdPerformanceAnalysisController(QObject):
    def __init__(self,service,ai_service,row,view):
        super().__init__(view);self.service,self.ai_service,self.row,self.view=service,ai_service,row,view
        self.client=AIClient(ai_service,self)
        view.analyze_requested.connect(self.analyze);view.cancel_requested.connect(self.cancel);view.finished.connect(lambda _:self.client.cancel())
        self.client.succeeded.connect(self.completed);self.client.failed.connect(view.show_error);self.client.finished.connect(lambda:view.set_busy(False))
    def analyze(self):
        if self.client.running:return
        try:
            current=self.service.get_record(self.row["id"])
            if current["revision"]!=self.row["revision"]:raise PerformanceError("数据已修改，请关闭窗口后重新打开分析。")
            prepared=self.ai_service.prepare_request(current);self.view.set_busy(True);self.client.start(prepared)
        except Exception as exc:self.view.set_busy(False);self.view.show_error(error_text(exc))
    def completed(self,result):
        try:self.service.save_analysis(self.row["id"],self.row["revision"],result);self.view.show_result(result)
        except Exception as exc:self.view.show_error(error_text(exc))
    def cancel(self):self.client.cancel();self.view.show_error("已取消分析。")

class AdPerformanceController(QObject):
    changed=pyqtSignal()
    def __init__(self,service,products,ai_service,view):
        super().__init__(view);self.service,self.products,self.ai_service,self.view=service,products,ai_service,view
        for signal,method in ((view.refresh_requested,self.refresh),(view.add_requested,self.add),(view.edit_requested,self.edit),(view.delete_requested,self.delete),(view.analyze_requested,self.analyze)):
            signal.connect(method)
        self.refresh()
    def refresh(self):
        try:self.view.set_rows(self.service.list_records(*self.view.filters()))
        except Exception as exc:self.view.set_rows([]);self.view.message.setText(error_text(exc))
    def selected(self):
        record_id=self.view.selected_id()
        if record_id is None:raise PerformanceError("请先选择一条广告数据。")
        return self.service.get_record(record_id)
    def editor(self,row=None):
        dialog=AdPerformanceDialog(self.products.list_products(),row,self.view)
        def save(draft):
            try:
                if row is None:self.service.create_record(draft)
                else:self.service.update_record(row["id"],row["revision"],draft)
                dialog.accept();self.refresh();self.changed.emit();self.view.message.setText("数据已保存。列表和排名各按自己的日期范围、币种筛选。")
            except Exception as exc:dialog.message.setText(error_text(exc))
        dialog.save_requested.connect(save);dialog.exec();dialog.deleteLater()
    def add(self):
        try:self.editor()
        except Exception as exc:self.view.message.setText(error_text(exc))
    def edit(self):
        try:self.editor(self.selected())
        except Exception as exc:self.view.message.setText(error_text(exc))
    def delete(self):
        try:
            row=self.selected()
            if QMessageBox.question(self.view,"删除广告数据","确认删除选中的数据及其AI建议？",QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes:
                self.service.delete_record(row["id"]);self.refresh();self.changed.emit()
        except Exception as exc:self.view.message.setText(error_text(exc))
    def analyze(self):
        try:
            row=self.selected();dialog=AdPerformanceAnalysisDialog(row,self.view)
            dialog.controller=AdPerformanceAnalysisController(self.service,self.ai_service,row,dialog)
            dialog.exec();dialog.deleteLater()
        except Exception as exc:self.view.message.setText(error_text(exc))
