"""Cancellable Qt HTTP adapter. No blocking network calls on the GUI thread."""

from PyQt6.QtCore import QByteArray, QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from domain.ai_analysis import AIError, MAX_RESPONSE_BYTES
from services.ai_service import AIRequest, AIService


class AIClient(QObject):
    succeeded = pyqtSignal(object)
    failed = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(self, service: AIService, parent=None):
        super().__init__(parent)
        self.service = service
        self.manager = QNetworkAccessManager(self)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._timeout)
        self.reply = None
        self._body = bytearray()
        self._failure = ""
        self._cancelled = False

    @property
    def running(self) -> bool:
        return self.reply is not None

    def start(self, prepared: AIRequest) -> None:
        if self.running:
            raise AIError("AI 请求正在进行，请等待或取消当前请求。")
        self._body.clear()
        self._failure = ""
        self._cancelled = False
        request = QNetworkRequest(QUrl(prepared.url))
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute, QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        for key, value in prepared.headers.items():
            request.setRawHeader(key.encode("ascii"), value.encode("ascii"))
        self.reply = self.manager.post(request, QByteArray(prepared.body))
        self.reply.setReadBufferSize(MAX_RESPONSE_BYTES + 1)
        self.reply.readyRead.connect(self._read)
        self.reply.finished.connect(self._complete)
        self.timer.start(int(prepared.timeout_seconds * 1000))

    def _read(self):
        if self.reply is None:
            return
        self._body.extend(bytes(self.reply.readAll()))
        if len(self._body) > MAX_RESPONSE_BYTES:
            self._failure = "AI 响应过大，请检查接口地址或缩短聊天记录。"
            self.reply.abort()

    def _timeout(self):
        if self.reply is not None:
            self._failure = "AI 请求超时，请稍后重试或调整 timeout_seconds。"
            self.reply.abort()

    def cancel(self):
        if self.reply is not None:
            self._cancelled = True
            self.reply.abort()

    def _complete(self):
        reply = self.reply
        if reply is None:
            return
        self.timer.stop()
        if reply.isOpen():
            self._body.extend(bytes(reply.readAll()))
        self.reply = None
        try:
            if self._cancelled:
                return
            if self._failure:
                raise AIError(self._failure)
            status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            if status is None:
                raise AIError("无法连接 AI 服务，请检查网络、代理、证书及接口地址。")
            if int(status) == 200 and reply.error() != QNetworkReply.NetworkError.NoError:
                raise AIError("AI 连接中断，请检查网络后重试。")
            self.succeeded.emit(self.service.parse_response(int(status), bytes(self._body)))
        except AIError as exc:
            self.failed.emit(str(exc))
        except Exception:
            self.failed.emit("AI 请求发生异常，请检查配置后重试。")
        finally:
            self._body.clear()
            reply.deleteLater()
            self.finished.emit()
