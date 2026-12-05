"""Daily manual observations, independent of existing sales totals."""
from datetime import date,datetime
from sqlalchemy import Date,DateTime,ForeignKey,Integer,Text,UniqueConstraint,CheckConstraint
from sqlalchemy.orm import Mapped,mapped_column
from database.models import Base
from database.product_models import utcnow

class AdPerformance(Base):
    __tablename__="ad_performance_records"
    __table_args__=(UniqueConstraint("owner_id","name","report_date","country","product_key","currency",name="unique_manual_ad_day"),
        CheckConstraint("spend_minor>=0 AND revenue_minor>=0 AND impressions>=0 AND clicks>=0 AND inquiries>=0 AND deals>=0"),)
    id:Mapped[int]=mapped_column(primary_key=True)
    owner_id:Mapped[int]=mapped_column(ForeignKey("users.id",ondelete="RESTRICT"),index=True)
    product_id:Mapped[int|None]=mapped_column(ForeignKey("products.id",ondelete="SET NULL"),nullable=True,index=True)
    product_key:Mapped[str]=mapped_column(Text)
    product_original_id:Mapped[int]=mapped_column(Integer)
    product_name:Mapped[str]=mapped_column(Text)
    name:Mapped[str]=mapped_column(Text,index=True)
    report_date:Mapped[date]=mapped_column(Date,index=True)
    country:Mapped[str]=mapped_column(Text)
    currency:Mapped[str]=mapped_column(Text)
    spend_minor:Mapped[int]=mapped_column(Integer)
    impressions:Mapped[int]=mapped_column(Integer)
    clicks:Mapped[int]=mapped_column(Integer)
    inquiries:Mapped[int]=mapped_column(Integer)
    deals:Mapped[int]=mapped_column(Integer)
    revenue_minor:Mapped[int]=mapped_column(Integer)
    revision:Mapped[int]=mapped_column(Integer,default=1)
    analysis_json:Mapped[str|None]=mapped_column(Text,nullable=True)
    analyzed_time:Mapped[datetime|None]=mapped_column(DateTime,nullable=True)
    created_time:Mapped[datetime]=mapped_column(DateTime,default=utcnow)
