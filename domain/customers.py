"""Customer values shared by services, controllers and views; no ORM or Qt."""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

CUSTOMER_TYPES = ("B端批发客户", "C端零售客户", "无效客户")
CUSTOMER_STATUSES = ("新客户", "已联系", "报价中", "谈判中", "成交", "流失")
SOURCE_SUGGESTIONS = ("Facebook", "WhatsApp", "网站", "展会", "转介绍", "其他")
CUSTOMER_COLUMNS = (
    ("id", "ID"), ("name", "姓名"), ("whatsapp", "WhatsApp号码"), ("country", "国家"),
    ("source", "客户来源"), ("customer_type", "客户类型"), ("product_interest", "产品兴趣"),
    ("estimated_order_amount", "预计订单金额"), ("status", "客户状态"),
    ("last_contact_time", "最后联系时间"), ("notes", "备注"), ("created_time", "创建时间"),
    ("deal_amount", "实际成交金额"), ("closed_time", "成交时间"),
)


@dataclass(frozen=True)
class CustomerDraft:
    name: str
    whatsapp: str = ""
    country: str = ""
    source: str = ""
    customer_type: str = CUSTOMER_TYPES[0]
    product_interest: str = ""
    estimated_order_amount: Decimal = Decimal("0.00")
    status: str = CUSTOMER_STATUSES[0]
    last_contact_time: datetime | None = None
    notes: str = ""
    deal_amount: Decimal | None = None
    closed_time: datetime | None = None


@dataclass(frozen=True)
class CustomerData(CustomerDraft):
    id: int = 0
    created_time: datetime | None = None
    owner_id: int = 0


@dataclass(frozen=True)
class CustomerFilters:
    keyword: str = ""
    country: str = ""
    source: str = ""
    customer_type: str = ""
    status: str = ""


def display_time(value: datetime | None) -> str:
    """All DTO timestamps are UTC-aware; show the Windows local time."""
    if value is None:
        return ""
    return value.astimezone().strftime("%Y-%m-%d %H:%M:%S")


def from_database_time(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=timezone.utc) if value is not None else None
