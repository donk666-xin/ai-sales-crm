"""Validate, persist and aggregate authorized manual advertising observations."""
import json
from datetime import date
from decimal import Decimal
from sqlalchemy import select,text
from sqlalchemy.exc import IntegrityError
from database.db import session_scope
from database.models import User
from database.product_models import Product,utcnow
from database.ad_performance_models import AdPerformance
from domain.ad_performance import PerformanceError,validate_draft,metrics,validate_analysis,CURRENCIES

class AdPerformanceService:
    def __init__(self,engine,actor): self.engine,self.actor=engine,actor

    def _actor(self,session):
        actor=session.get(User,self.actor.id)
        if actor is None or actor.role not in ("admin","sales"): raise PerformanceError("登录身份已失效。")
        return actor

    def _find(self,session,record_id):
        actor=self._actor(session);row=session.get(AdPerformance,record_id)
        if row is None or (actor.role!="admin" and row.owner_id!=actor.id): raise PerformanceError("广告记录不存在或无权访问。")
        return row

    @staticmethod
    def _data(row):
        result={column.name:getattr(row,column.name) for column in AdPerformance.__table__.columns}
        result["metrics"]=metrics(result)
        return result

    def _product(self,session,product_id):
        actor=self._actor(session);product=session.get(Product,product_id)
        if product is None or (actor.role!="admin" and product.owner_id!=actor.id): raise PerformanceError("产品不存在或无权访问。")
        return product

    def create_record(self,draft):
        values=validate_draft(draft)
        try:
            with session_scope(self.engine) as session:
                product=self._product(session,draft.product_id)
                row=AdPerformance(**values,owner_id=self.actor.id,product_id=product.id,product_key=f"{product.id}:{product.created_time.isoformat()}",product_original_id=product.id,product_name=product.name)
                session.add(row);session.flush();return self._data(row)
        except IntegrityError:
            raise PerformanceError("同一录入者、广告名称、日期、国家、产品和币种已有记录，请编辑原记录，避免重复统计。") from None

    def update_record(self,record_id,revision,draft):
        values=validate_draft(draft)
        try:
            with session_scope(self.engine) as session:
                session.execute(text("BEGIN IMMEDIATE"));row=self._find(session,record_id)
                if row.revision!=revision: raise PerformanceError("记录已修改，请刷新后重试。")
                if row.product_id is None and draft.product_id==row.product_original_id:
                    # Keep historical product identity when its source was deleted.
                    pass
                else:
                    product=self._product(session,draft.product_id)
                    row.product_id=product.id;row.product_key=f"{product.id}:{product.created_time.isoformat()}";row.product_original_id=product.id;row.product_name=product.name
                for key,value in values.items():setattr(row,key,value)
                row.revision+=1;row.analysis_json=None;row.analyzed_time=None;session.flush()
        except IntegrityError:
            raise PerformanceError("修改后与已有广告记录重复，请检查日期、名称、国家、产品和币种。") from None

    def delete_record(self,record_id):
        with session_scope(self.engine) as session:session.delete(self._find(session,record_id))

    def get_record(self,record_id):
        with session_scope(self.engine) as session:return self._data(self._find(session,record_id))

    def list_records(self,start,end,currency):
        if type(start) is not date or type(end) is not date or start>end: raise PerformanceError("日期范围无效，开始日期不能晚于结束日期。")
        if currency not in CURRENCIES: raise PerformanceError("请选择币种，不能混合不同币种统计。")
        with session_scope(self.engine) as session:
            actor=self._actor(session)
            query=select(AdPerformance).where(AdPerformance.report_date>=start,AdPerformance.report_date<=end,AdPerformance.currency==currency)
            if actor.role!="admin":query=query.where(AdPerformance.owner_id==actor.id)
            return [self._data(row) for row in session.scalars(query.order_by(AdPerformance.report_date.desc(),AdPerformance.id.desc()))]

    def ranking(self,start,end,currency):
        groups={}
        for row in self.list_records(start,end,currency):
            key=(row["owner_id"],row["name"],row["country"],row["product_key"],row["currency"])
            if key not in groups:
                groups[key]={k:row[k] for k in ("owner_id","name","country","product_name","currency")}
                groups[key].update({k:0 for k in ("spend_minor","revenue_minor","impressions","clicks","inquiries","deals")})
            for field in ("spend_minor","revenue_minor","impressions","clicks","inquiries","deals"):groups[key][field]+=row[field]
        rows=list(groups.values())
        for row in rows:row["metrics"]=metrics(row)
        return sorted(rows,key=lambda r:(r["metrics"]["ROI"] is None,-(r["metrics"]["ROI"] or Decimal(0)),-r["spend_minor"],r["name"],r["owner_id"]))

    def save_analysis(self,record_id,revision,result):
        result=validate_analysis(json.dumps(result,ensure_ascii=False))
        with session_scope(self.engine) as session:
            session.execute(text("BEGIN IMMEDIATE"));row=self._find(session,record_id)
            if row.revision!=revision:raise PerformanceError("记录已修改，旧分析未保存，请重新分析。")
            row.analysis_json=json.dumps(result,ensure_ascii=False);row.analyzed_time=utcnow()
