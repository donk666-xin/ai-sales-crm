"""Saved strategy plans, independent of CRM tables."""
from datetime import datetime
from sqlalchemy import ForeignKey, Integer, Text, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column
from database.models import Base
from database.product_models import utcnow

class AdStrategyPlan(Base):
    __tablename__ = "ad_strategy_plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    request_id: Mapped[str] = mapped_column(String(36), unique=True)
    product_revision: Mapped[int] = mapped_column(Integer)
    product_snapshot_json: Mapped[str] = mapped_column(Text)
    input_json: Mapped[str] = mapped_column(Text)
    result_json: Mapped[str] = mapped_column(Text)
    report_text: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    created_time: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
