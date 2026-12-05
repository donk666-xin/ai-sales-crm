"""Additive product table; existing CRM models remain unchanged."""
from datetime import datetime, timezone
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column
from database.models import Base

def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)

class Product(Base):
    __tablename__ = "products"
    __table_args__ = (CheckConstraint("cost IS NULL OR cost >= 0"), CheckConstraint("revision > 0"), CheckConstraint("customer_type IN ('B端批发客户','C端零售客户','B端和C端客户')"))
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    name: Mapped[str] = mapped_column(Text, index=True)
    category: Mapped[str] = mapped_column(Text, default="")
    price_range: Mapped[str] = mapped_column(Text, default="")
    cost: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_market: Mapped[str] = mapped_column(Text, default="")
    features: Mapped[str] = mapped_column(Text, default="")
    customer_type: Mapped[str] = mapped_column(Text)
    keywords: Mapped[str] = mapped_column(Text, default="")
    image_path: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    analysis_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    analyzed_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_time: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_time: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
