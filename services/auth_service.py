"""Account validation, persistence and authorization, independent of Qt."""

from dataclasses import dataclass

from sqlalchemy import Engine, select, text
from sqlalchemy.exc import IntegrityError

from database.db import session_scope
from database.models import User
from services.password_service import hash_password, verify_password

ROLE_LABELS = {"admin": "管理员", "sales": "销售员"}


class AuthError(ValueError):
    """An expected authentication or account validation error safe to display."""


@dataclass(frozen=True)
class UserInfo:
    id: int
    username: str
    role: str

    @property
    def role_label(self) -> str:
        return ROLE_LABELS[self.role]


class AuthService:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self._dummy_hash = hash_password("not-a-real-account-password")

    def has_users(self) -> bool:
        with session_scope(self.engine) as session:
            return session.scalar(select(User.id).limit(1)) is not None

    @staticmethod
    def _credentials(username: str, password: str, *, creating: bool) -> str:
        username = username.strip().casefold()
        if not username or len(username) > 64 or any(c.isspace() or not c.isprintable() for c in username):
            raise AuthError("用户名须为 1–64 个字符，不能包含空白或控制字符。")
        if not password or len(password) > 128:
            raise AuthError("请输入密码（最多 128 个字符）。")
        if creating and (len(password) < 8 or not password.strip()):
            raise AuthError("密码须为 8–128 个字符，且不能全为空白。")
        return username

    def authenticate(self, username: str, password: str) -> UserInfo:
        username = self._credentials(username, password, creating=False)
        with session_scope(self.engine) as session:
            user = session.scalar(select(User).where(User.username == username))
            valid = verify_password(password, user.password if user else self._dummy_hash)
            if not valid or user is None or user.role not in ROLE_LABELS:
                raise AuthError("用户名或密码错误。")
            return UserInfo(user.id, user.username, user.role)

    def bootstrap_admin(self, username: str, password: str) -> UserInfo:
        """Only an empty database can bootstrap; serialize competing first launches."""
        return self._create(username, password, "admin", actor=None)

    def create_user(self, actor: UserInfo, username: str, password: str, role: str) -> UserInfo:
        if actor is None:
            raise AuthError("仅管理员可以创建用户。")
        return self._create(username, password, role, actor=actor)

    def _create(self, username: str, password: str, role: str, actor: UserInfo | None) -> UserInfo:
        username = self._credentials(username, password, creating=True)
        if role not in ROLE_LABELS:
            raise AuthError("不支持的用户角色。")
        encoded = hash_password(password)
        try:
            with session_scope(self.engine) as session:
                session.execute(text("BEGIN IMMEDIATE"))
                if actor is None:
                    if session.scalar(select(User.id).limit(1)) is not None:
                        raise AuthError("管理员已初始化，请关闭窗口后重新启动并登录。")
                else:
                    current_actor = session.get(User, actor.id)
                    if current_actor is None or current_actor.role != "admin":
                        raise AuthError("仅管理员可以创建用户。")
                user = User(username=username, password=encoded, role=role)
                session.add(user)
                session.flush()
                return UserInfo(user.id, user.username, user.role)
        except IntegrityError as exc:
            raise AuthError("用户名已存在。") from exc
