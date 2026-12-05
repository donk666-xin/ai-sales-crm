"""AI workflow controller: permission checks, asynchronous requests and results."""

from PyQt6.QtCore import QObject

from domain.ai_analysis import AIError
from services.ai_client import AIClient
from services.customer_service import CustomerError


class AIAnalysisController(QObject):
    def __init__(self, service, customer_service, customer_id, view):
        super().__init__(view)
        self.service = service
        self.customer_service = customer_service
        self.customer_id = customer_id
        self.view = view
        self.client = AIClient(service, self)
        view.analysis_requested.connect(self.analyze)
        view.cancel_requested.connect(self.cancel)
        view.finished.connect(self._closed)
        self.client.succeeded.connect(self._show_result)
        self.client.failed.connect(view.show_error)
        self.client.finished.connect(self._finished)

    def analyze(self, chat_history):
        if self.client.running:
            return
        try:
            # Recheck scope at submission, not just when the dialog opens.
            self.customer_service.get_customer(self.customer_id)
            prepared = self.service.prepare_request(chat_history)
            self.view.set_busy(True)
            self.client.start(prepared)
        except (AIError, CustomerError) as exc:
            self.view.set_busy(False)
            self.view.show_error(str(exc))
        except Exception:
            self.view.set_busy(False)
            self.view.show_error("无法开始分析，请检查配置和客户数据后重试。")

    def _show_result(self, result):
        try:
            self.customer_service.get_customer(self.customer_id)
            self.view.show_result(result)
        except CustomerError as exc:
            self.view.show_error(str(exc))
        except Exception:
            self.view.show_error("无法读取客户资料，请刷新客户列表后重试。")

    def _finished(self):
        self.view.set_busy(False)

    def cancel(self):
        self.client.cancel()
        self.view.show_error("已取消分析。")

    def _closed(self, result):
        self.client.cancel()
