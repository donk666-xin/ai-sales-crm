"""Append-only analysis history and explicit CRM associations."""
from datetime import datetime
from sqlalchemy import ForeignKey, Integer, Text, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from database.models import Base
from database.product_models import utcnow

class PersonaAnalysis(Base):
    __tablename__ = "persona_analyses"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    product_revision: Mapped[int] = mapped_column(Integer)
    product_snapshot_json: Mapped[str] = mapped_column(Text)
    result_json: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    created_time: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

class PersonaCustomer(Base):
    __tablename__ = "persona_customers"
    analysis_id: Mapped[int] = mapped_column(ForeignKey("persona_analyses.id", ondelete="CASCADE"), primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), primary_key=True, index=True)
