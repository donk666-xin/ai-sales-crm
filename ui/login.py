"""Login and first-run setup; database operations belong to AuthService."""

import logging

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from services.auth_service import AuthError, AuthService, UserInfo


class LoginDialog(QDialog):
    def __init__(self, app_name: str, auth_service: AuthService, *, first_run: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.auth_service = auth_service
        self.first_run = first_run
        self.current_user: UserInfo | None = None
        self.setWindowTitle(f"{app_name} - {'初始化管理员' if first_run else '登录'}")
        self.setMinimumSize(440, 320)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(16)
        title = QLabel(app_name)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = title.font()
        font.setPointSize(20)
        title.setFont(font)
        layout.addWidget(title)
        self.description = QLabel("首次使用，请创建管理员账号（密码至少 8 位）。" if first_run else "请输入用户名和密码。")
        self.description.setWordWrap(True)
        layout.addWidget(self.description)
        form = QFormLayout()
        self.username_input = QLineEdit()
        self.username_input.setMaxLength(64)
        self.password_input = QLineEdit()
        self.password_input.setMaxLength(128)
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm_input = QLineEdit()
        self.confirm_input.setMaxLength(128)
        self.confirm_input.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("用户名", self.username_input)
        form.addRow("密码", self.password_input)
        form.addRow("确认密码", self.confirm_input)
        form.setRowVisible(self.confirm_input, first_run)
        self.form = form
        layout.addLayout(form)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.message)
        self.submit_button = QPushButton("创建管理员" if first_run else "登录")
        self.submit_button.setDefault(True)
        self.submit_button.clicked.connect(self.submit)
        layout.addWidget(self.submit_button)
        self.username_input.setFocus()

    def submit(self) -> None:
        self.submit_button.setEnabled(False)
        self.message.clear()
        try:
            username, password = self.username_input.text(), self.password_input.text()
            if self.first_run:
                if password != self.confirm_input.text():
                    raise AuthError("两次输入的密码不一致。")
                self.auth_service.bootstrap_admin(username, password)
                self.first_run = False
                self.form.setRowVisible(self.confirm_input, False)
                self.confirm_input.clear()
                self.password_input.clear()
                self.description.setText("管理员创建成功，请输入密码登录。")
                self.setWindowTitle("AI Sales CRM - 登录")
                self.submit_button.setText("登录")
                self.password_input.setFocus()
            else:
                self.current_user = self.auth_service.authenticate(username, password)
                self.password_input.clear()
                self.accept()
        except AuthError as exc:
            self.message.setText(str(exc))
        except Exception:
            logging.getLogger(__name__).error("Account operation failed")
            self.message.setText("暂时无法访问账号数据，请稍后重试。")
        finally:
            self.submit_button.setEnabled(True)
