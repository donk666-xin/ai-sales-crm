"""Per-account daily report history with a bounded generation lease."""
from datetime import date,datetime
from sqlalchemy import Date,DateTime,Text,ForeignKey,UniqueConstraint
from sqlalchemy.orm import Mapped,mapped_column
from database.models import Base
from database.product_models import utcnow
class OperationsPlan(Base):
    __tablename__="operations_daily_plans"
    __table_args__=(UniqueConstraint("owner_id","report_date","currency","scope_role"),)
    id:Mapped[int]=mapped_column(primary_key=True)
    owner_id:Mapped[int]=mapped_column(ForeignKey("users.id",ondelete="RESTRICT"),index=True)
    report_date:Mapped[date]=mapped_column(Date,index=True)
    currency:Mapped[str]=mapped_column(Text)
    scope_role:Mapped[str]=mapped_column(Text)
    status:Mapped[str]=mapped_column(Text)
    token:Mapped[str]=mapped_column(Text)
    snapshot_json:Mapped[str]=mapped_column(Text)
    result_json:Mapped[str|None]=mapped_column(Text,nullable=True)
    model:Mapped[str]=mapped_column(Text,default="")
    updated_time:Mapped[datetime]=mapped_column(DateTime,default=utcnow)
