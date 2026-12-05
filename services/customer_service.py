"""Customer persistence, validation and record authorization, independent of Qt."""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import re

from sqlalchemy import Engine, or_, select

from database.db import session_scope
from database.models import Customer, User
from domain.customers import (
    CUSTOMER_STATUSES, CUSTOMER_TYPES, CustomerData, CustomerDraft, CustomerFilters,
    from_database_time,
)
from services.auth_service import UserInfo


class CustomerError(ValueError):
    """An expected, user-readable customer operation failure."""


class CustomerService:
    def __init__(self, engine: Engine, actor: UserInfo) -> None:
        self.engine = engine
        self.actor = actor

    def _query(self, session):
        actor = session.get(User, self.actor.id)
        if actor is None or actor.role not in ("admin", "sales"):
            raise CustomerError("登录身份已失效，请重新登录。")
        query = select(Customer)
        if actor.role != "admin":
            query = query.where(Customer.owner_id == actor.id)
        return query

    @staticmethod
    def _data(customer: Customer) -> CustomerData:
        return CustomerData(
            id=customer.id, name=customer.name, whatsapp=customer.whatsapp,
            country=customer.country, source=customer.source, customer_type=customer.customer_type,
            product_interest=customer.product_interest,
            estimated_order_amount=Decimal(customer.estimated_order_amount) / 100,
            status=customer.status, last_contact_time=from_database_time(customer.last_contact_time),
            notes=customer.notes, created_time=from_database_time(customer.created_time),
            owner_id=customer.owner_id,
            deal_amount=Decimal(customer.deal_amount) / 100 if customer.deal_amount is not None else None,
            closed_time=from_database_time(customer.closed_time),
        )

    @staticmethod
    def _validate(draft: CustomerDraft) -> dict:
        values = {}
        for field, label, limit in (
            ("name", "姓名", 100), ("country", "国家", 100), ("source", "客户来源", 100),
            ("product_interest", "产品兴趣", 500), ("notes", "备注", 5000),
        ):
            value = getattr(draft, field)
            if not isinstance(value, str):
                raise CustomerError(f"{label}格式不正确。")
            value = value.strip()
            if len(value) > limit:
                raise CustomerError(f"{label}最多 {limit} 个字符。")
            if any(ord(char) < 32 and char not in "\n\r\t" for char in value):
                raise CustomerError(f"{label}包含不支持的控制字符。")
            values[field] = value
        if not values["name"]:
            raise CustomerError("请输入客户姓名。")
        if draft.customer_type not in CUSTOMER_TYPES or draft.status not in CUSTOMER_STATUSES:
            raise CustomerError("请选择有效的客户类型和状态。")
        phone = re.sub(r"[\s()\-]", "", draft.whatsapp)
        if phone and re.fullmatch(r"\+?[0-9]{6,15}", phone) is None:
            raise CustomerError("WhatsApp 号码须为 6–15 位数字，可带 +、空格、括号和连字符。")
        amount = CustomerService._money_cents(draft.estimated_order_amount, "预计订单金额")
        deal_amount = CustomerService._money_cents(draft.deal_amount, "实际成交金额") if draft.deal_amount is not None else None
        closed = draft.closed_time
        if draft.status != "成交" and (deal_amount is not None or closed is not None):
            raise CustomerError("只有成交客户可以填写实际成交金额和成交时间。")
        if closed is not None:
            if not isinstance(closed, datetime) or closed.tzinfo is None or closed.utcoffset() is None:
                raise CustomerError("成交时间须包含时区信息。")
            closed = closed.astimezone(timezone.utc)
            if closed > datetime.now(timezone.utc):
                raise CustomerError("成交时间不能晚于当前时间。")
            closed = closed.replace(tzinfo=None)
        contact = draft.last_contact_time
        if contact is not None:
            if not isinstance(contact, datetime) or contact.tzinfo is None or contact.utcoffset() is None:
                raise CustomerError("最后联系时间须包含时区信息。")
            contact = contact.astimezone(timezone.utc).replace(tzinfo=None)
        values.update(
            whatsapp=phone, customer_type=draft.customer_type, status=draft.status,
            estimated_order_amount=amount, last_contact_time=contact,
            deal_amount=deal_amount, closed_time=closed,
        )
        return values

    @staticmethod
    def _money_cents(value, label: str) -> int:
        try:
            amount = Decimal(str(value))
            if not amount.is_finite() or not Decimal("0") <= amount <= Decimal("999999999.99"):
                raise ValueError
            if amount != amount.quantize(Decimal("0.01")):
                raise ValueError
        except (InvalidOperation, ValueError):
            raise CustomerError(f"{label}须为 0–999999999.99，最多两位小数。") from None
        return int(amount * 100)

    def list_customers(self, filters: CustomerFilters = CustomerFilters()) -> list[CustomerData]:
        if filters.customer_type and filters.customer_type not in CUSTOMER_TYPES:
            raise CustomerError("客户类型筛选无效。")
        if filters.status and filters.status not in CUSTOMER_STATUSES:
            raise CustomerError("客户状态筛选无效。")
        with session_scope(self.engine) as session:
            query = self._query(session)
            keyword = filters.keyword.strip()
            if keyword:
                # Literal matching escapes % and _ instead of accepting SQL wildcards.
                query = query.where(or_(*(column.icontains(keyword, autoescape=True) for column in (
                    Customer.name, Customer.whatsapp, Customer.country, Customer.source,
                    Customer.product_interest, Customer.notes,
                ))))
            for field in ("country", "source", "customer_type", "status"):
                value = getattr(filters, field).strip()
                if value:
                    query = query.where(getattr(Customer, field) == value)
            return [self._data(customer) for customer in session.scalars(query.order_by(Customer.id.desc()))]

    def _find(self, session, customer_id: int) -> Customer:
        customer = session.scalar(self._query(session).where(Customer.id == customer_id))
        if customer is None:
            raise CustomerError("客户不存在或您无权访问，可能已被删除。")
        return customer

    def get_customer(self, customer_id: int) -> CustomerData:
        with session_scope(self.engine) as session:
            return self._data(self._find(session, customer_id))

    def create_customer(self, draft: CustomerDraft) -> CustomerData:
        values = self._validate(draft)
        with session_scope(self.engine) as session:
            self._query(session)  # Revalidate the current user's role before writing.
            if values["status"] == "成交" and values["closed_time"] is None:
                values["closed_time"] = datetime.now(timezone.utc).replace(tzinfo=None)
            customer = Customer(**values, owner_id=self.actor.id)
            session.add(customer)
            session.flush()
            return self._data(customer)

    def update_customer(self, customer_id: int, draft: CustomerDraft) -> CustomerData:
        values = self._validate(draft)
        with session_scope(self.engine) as session:
            customer = self._find(session, customer_id)
            if values["status"] == "成交" and values["closed_time"] is None:
                values["closed_time"] = customer.closed_time if customer.status == "成交" else datetime.now(timezone.utc).replace(tzinfo=None)
            for field, value in values.items():
                setattr(customer, field, value)
            session.flush()
            return self._data(customer)

    def delete_customer(self, customer_id: int) -> None:
        with session_scope(self.engine) as session:
            session.delete(self._find(session, customer_id))

    def record_contact(self, customer_id: int) -> CustomerData:
        """Record a user-confirmed contact now; this does not send any message."""
        with session_scope(self.engine) as session:
            customer = self._find(session, customer_id)
            customer.last_contact_time = datetime.now(timezone.utc).replace(tzinfo=None)
            if customer.status == "新客户":
                customer.status = "已联系"
            session.flush()
            return self._data(customer)
