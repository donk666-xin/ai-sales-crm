"""Administrator account creation form, backed by the authentication service."""

import logging

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from services.auth_service import AuthError, AuthService, ROLE_LABELS, UserInfo


class CreateUserDialog(QDialog):
    def __init__(self, auth_service: AuthService, actor: UserInfo, parent=None) -> None:
        super().__init__(parent)
        self.auth_service, self.actor = auth_service, actor
        self.setWindowTitle("创建用户")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.username_input = QLineEdit()
        self.username_input.setMaxLength(64)
        self.password_input = QLineEdit()
        self.confirm_input = QLineEdit()
        for field in (self.password_input, self.confirm_input):
            field.setEchoMode(QLineEdit.EchoMode.Password)
            field.setMaxLength(128)
        self.role_input = QComboBox()
        for role in ("sales", "admin"):
            self.role_input.addItem(ROLE_LABELS[role], role)
        form.addRow("用户名", self.username_input)
        form.addRow("密码（至少 8 位）", self.password_input)
        form.addRow("确认密码", self.confirm_input)
        form.addRow("角色", self.role_input)
        layout.addLayout(form)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.message)
        self.submit_button = QPushButton("创建用户")
        self.submit_button.setDefault(True)
        self.submit_button.clicked.connect(self.submit)
        layout.addWidget(self.submit_button)

    def submit(self) -> None:
        self.submit_button.setEnabled(False)
        try:
            if self.password_input.text() != self.confirm_input.text():
                raise AuthError("两次输入的密码不一致。")
            user = self.auth_service.create_user(
                self.actor, self.username_input.text(), self.password_input.text(), self.role_input.currentData()
            )
            self.password_input.clear()
            self.confirm_input.clear()
            self.message.setText(f"用户 {user.username}（{user.role_label}）已创建。")
            self.username_input.clear()
        except AuthError as exc:
            self.message.setText(str(exc))
        except Exception:
            logging.getLogger(__name__).error("Account creation failed")
            self.message.setText("暂时无法创建用户，请稍后重试。")
        finally:
            self.submit_button.setEnabled(True)
