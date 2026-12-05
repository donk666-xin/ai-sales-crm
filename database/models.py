"""SQLAlchemy models for local users and customers."""

from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class for future SQLAlchemy models."""


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('admin', 'sales')", name="valid_user_role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    # SQLite stores a naive datetime; values in this column always represent UTC.
    created_time: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), nullable=False
    )


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (
        CheckConstraint("customer_type IN ('B端批发客户', 'C端零售客户', '无效客户')", name="valid_customer_type"),
        CheckConstraint("status IN ('新客户', '已联系', '报价中', '谈判中', '成交', '流失')", name="valid_customer_status"),
        CheckConstraint("estimated_order_amount >= 0", name="nonnegative_order_amount"),
        CheckConstraint("deal_amount IS NULL OR deal_amount >= 0", name="nonnegative_deal_amount"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    whatsapp: Mapped[str] = mapped_column(String(20), default="", nullable=False, index=True)
    country: Mapped[str] = mapped_column(String(100), default="", nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(100), default="", nullable=False, index=True)
    customer_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    product_interest: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    # Store minor units as integers to avoid SQLite floating-point rounding.
    estimated_order_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    last_contact_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_time: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), nullable=False
    )
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    deal_amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    closed_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
