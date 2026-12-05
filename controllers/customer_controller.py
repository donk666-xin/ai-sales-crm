"""Customer MVC controller: orchestrate commands, dialogs, refresh and export."""

import logging
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal

from config.settings import application_config_path
from controllers.ai_controller import AIAnalysisController
from controllers.ai_reply_controller import AIReplyController
from services.ai_reply_service import AIReplyService
from services.ai_service import AIService
from services.customer_service import CustomerError, CustomerService
from services.excel_service import export_customers
from ui.customer_list import CustomerListView
from ui.ai_analysis import AIAnalysisDialog
from ui.ai_reply import AIReplyDialog


class CustomerController(QObject):
    customers_changed = pyqtSignal()

    def __init__(self, service: CustomerService, view: CustomerListView, ai_service: AIService | None = None):
        super().__init__(view)
        self.service = service
        self.view = view
        self.ai_service = ai_service
        for signal, callback in (
            (view.search_requested, self.refresh), (view.add_requested, self.add),
            (view.edit_requested, self.edit), (view.delete_requested, self.delete),
            (view.detail_requested, self.detail), (view.export_requested, self.export),
            (view.ai_requested, self.analyze_customer),
            (view.reply_requested, self.reply_customer),
        ):
            signal.connect(callback)
        self.refresh()

    def reply_customer(self):
        try:
            customer = self._selected()
            config_path = self.ai_service.config_path if self.ai_service else application_config_path()
            service = AIReplyService(config_path)
            dialog = AIReplyDialog(customer, config_path, self.view)
            dialog.controller = AIReplyController(service, self.service, customer.id, dialog)
            dialog.exec()
            dialog.deleteLater()
        except Exception as exc:
            self._error(exc)

    def analyze_customer(self):
        try:
            customer = self._selected()
            service = self.ai_service or AIService(application_config_path())
            dialog = AIAnalysisDialog(customer, service.config_path, self.view)
            dialog.controller = AIAnalysisController(service, self.service, customer.id, dialog)
            dialog.exec()
            dialog.deleteLater()
        except Exception as exc:
            self._error(exc)

    def _error(self, error, target=None):
        if isinstance(error, CustomerError):
            message = str(error)
        else:
            logging.getLogger(__name__).error("Customer operation failed (%s)", type(error).__name__)
            message = "操作失败，请检查数据库或文件是否可访问后重试。"
        if target is not None:
            target.show_error(message)
        else:
            self.view.show_message(message)

    def refresh(self):
        try:
            self.view.set_customers(self.service.list_customers(self.view.filters()))
            return True
        except Exception as exc:
            self.view.set_customers([])
            self._error(exc)
            return False

    def _selected(self):
        customer_id = self.view.selected_id()
        if customer_id is None:
            raise CustomerError("请先选择一位客户。")
        return self.service.get_customer(customer_id)

    def _editor(self, customer=None):
        dialog = self.view.make_dialog(customer)

        def save(draft):
            dialog.save_button.setEnabled(False)
            try:
                if customer is None:
                    self.service.create_customer(draft)
                else:
                    self.service.update_customer(customer.id, draft)
            except Exception as exc:
                self._error(exc, dialog)
            else:
                dialog.accept()
                self.customers_changed.emit()
                if self.refresh():
                    self.view.show_message(f"保存成功 · 当前筛选结果 {self.view.model.rowCount()} 位客户")
            finally:
                dialog.save_button.setEnabled(True)

        dialog.save_requested.connect(save)
        dialog.exec()
        dialog.deleteLater()

    def add(self):
        self._editor()

    def edit(self):
        try:
            self._editor(self._selected())
        except Exception as exc:
            self._error(exc)

    def edit_customer_id(self, customer_id):
        try:
            self._editor(self.service.get_customer(customer_id))
        except Exception as exc:
            self._error(exc)

    def detail(self):
        try:
            dialog = self.view.make_dialog(self._selected(), read_only=True)
            dialog.exec()
            dialog.deleteLater()
        except Exception as exc:
            self._error(exc)

    def delete(self):
        try:
            customer = self._selected()
            if self.view.confirm_delete(customer):
                self.service.delete_customer(customer.id)
                self.customers_changed.emit()
                if self.refresh():
                    self.view.show_message(f"客户已删除 · 当前筛选结果 {self.view.model.rowCount()} 位客户")
        except Exception as exc:
            self._error(exc)

    def export(self):
        path = self.view.export_path()
        if not path:
            return
        try:
            customers = self.service.list_customers(self.view.filters())
            self.view.set_customers(customers)
            count = export_customers(customers, Path(path))
            self.view.show_message(f"已导出 {count} 位客户：{path}")
        except (ValueError, OSError) as exc:
            self.view.show_message(f"导出失败：{exc}。请检查路径；若文件已在 Excel 打开，请先关闭。")
        except Exception as exc:
            self._error(exc)
