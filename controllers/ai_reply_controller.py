"""Sales reply workflow, keeping UI independent of storage and HTTP logic."""

from PyQt6.QtCore import QObject

from domain.ai_analysis import AIError
from services.ai_client import AIClient
from services.customer_service import CustomerError


class AIReplyController(QObject):
    def __init__(self, service, customer_service, customer_id, view):
        super().__init__(view)
        self.service, self.customer_service = service, customer_service
        self.customer_id, self.view = customer_id, view
        self.client = AIClient(service, self)
        view.generation_requested.connect(self.generate)
        view.cancel_requested.connect(self.cancel)
        view.finished.connect(self._closed)
        self.client.succeeded.connect(self._show_result)
        self.client.failed.connect(view.show_error)
        self.client.finished.connect(self._finished)

    def generate(self, draft):
        if self.client.running:
            return
        try:
            self.customer_service.get_customer(self.customer_id)
            prepared = self.service.prepare_request(draft)
            self.view.set_busy(True)
            self.client.start(prepared)
        except (AIError, CustomerError) as exc:
            self.view.set_busy(False)
            self.view.show_error(str(exc))
        except Exception:
            self.view.set_busy(False)
            self.view.show_error("无法生成回复，请检查配置及客户数据后重试。")

    def _show_result(self, reply):
        try:
            self.customer_service.get_customer(self.customer_id)
            self.view.show_result(reply)
        except CustomerError as exc:
            self.view.show_error(str(exc))
        except Exception:
            self.view.show_error("无法读取客户资料，请刷新列表后重试。")

    def _finished(self):
        self.view.set_busy(False)

    def cancel(self):
        self.client.cancel()
        self.view.show_error("已取消生成。")

    def _closed(self, result):
        self.client.cancel()
