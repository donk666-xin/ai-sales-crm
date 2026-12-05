"""Combine authorized product/persona/ad/CRM data without inventing attribution."""
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import json
from uuid import uuid4
from sqlalchemy import select,text
from database.db import session_scope
from database.models import User
from database.product_models import utcnow
from database.growth_report_models import GrowthReport
from services.product_service import ProductService
from services.persona_service import PersonaService
from services.customer_service import CustomerService
from services.ad_performance_service import AdPerformanceService
from domain.ad_performance import metrics
from domain.growth_dashboard import validate_report

class GrowthError(ValueError):pass

class GrowthDashboardService:
    report_model = GrowthReport
    validate_result = staticmethod(validate_report)
    def __init__(self,engine,actor):self.engine,self.actor=engine,actor
    def _actor(self,session):
        actor=session.get(User,self.actor.id)
        if actor is None or actor.role not in ("admin","sales"):raise GrowthError("登录身份已失效。")
        return actor
    def snapshot(self,currency="USD",now=None):
        now=now or datetime.now().astimezone()
        if now.tzinfo is None:raise GrowthError("快照时间须包含时区。")
        with session_scope(self.engine) as session:scope_role=self._actor(session).role
        day=now.date();start=day-timedelta(days=29)
        products=ProductService(self.engine,self.actor).list_products()
        personas=PersonaService(self.engine,self.actor).list_history()
        customers=CustomerService(self.engine,self.actor).list_customers()
        ads=AdPerformanceService(self.engine,self.actor)
        records=ads.list_records(start,day,currency);ranking=ads.ranking(start,day,currency)
        hot={p.id:{"id":p.id,"name":p.name,"inquiries":0,"deals":0,"analysis":json.loads(p.analysis_json) if p.analysis_json else None,"personas":[]} for p in products}
        for row in records:
            if row["product_id"] in hot:
                hot[row["product_id"]]["inquiries"]+=row["inquiries"];hot[row["product_id"]]["deals"]+=row["deals"]
        for row in personas:
            if row["product_id"] in hot and len(hot[row["product_id"]]["personas"])<1:hot[row["product_id"]]["personas"].append(row["result"])
        popular=sorted(hot.values(),key=lambda p:(-p["inquiries"],-p["deals"],p["id"]))[:10]
        # Customer value is actual cumulative deal amount; CRM has no currency column.
        valuable=sorted([c for c in customers if c.status=="成交" and c.deal_amount is not None],key=lambda c:(-c.deal_amount,c.id))[:10]
        local_date=lambda dt:dt.astimezone(now.tzinfo).date() if dt else None
        new=[c for c in customers if local_date(c.created_time)==day]
        won=[c for c in customers if c.status=="成交" and local_date(c.closed_time)==day]
        todays=[r for r in records if r["report_date"]==day]
        totals={key:sum(row[key] for row in todays) for key in ("spend_minor","revenue_minor","impressions","clicks","inquiries","deals")}
        totals["metrics"]=metrics(totals)
        with session_scope(self.engine) as session:
            if self._actor(session).role!=scope_role:raise GrowthError("权限已变化，请重新读取数据。")
        return {"as_of":now.isoformat(),"date":day.isoformat(),"currency":currency,"period_start":start.isoformat(),"scope_role":scope_role,
            "new_customers":len(new),"today_won":len(won),"today_crm_deal_amount":str(sum((c.deal_amount or Decimal(0) for c in won),Decimal(0))),
            "missing_deal_amount":sum(c.deal_amount is None for c in won),"customer_total":len(customers),"product_total":len(products),"persona_total":len(personas),
            "popular":popular,"best_ads":sorted(ranking,key=lambda r:(-r["inquiries"],r["spend_minor"],r["name"]))[:10],"roi_ranking":ranking[:10],
            "valuable_customers":[{"id":c.id,"name":c.name,"deal_amount":str(c.deal_amount)} for c in valuable],
            "today_ads":totals,"today_ad_rows":len(todays),
            "notes":"热门产品按近30天广告咨询数；最佳广告按近30天咨询量；ROI单币种。客户价值按实际成交金额，CRM金额未标币种，仅在原有统一币种前提下比较。广告与CRM成交不得相加，无可靠产品成交归因。"}

    def list_reports(self):
        with session_scope(self.engine) as session:
            actor=self._actor(session)
            return [self._data(row) for row in session.scalars(select(self.report_model).where(self.report_model.owner_id==actor.id,self.report_model.scope_role==actor.role).order_by(self.report_model.report_date.desc(),self.report_model.id.desc()))]
    @staticmethod
    def _data(row):
        return {"id":row.id,"date":row.report_date.isoformat(),"currency":row.currency,"status":row.status,"model":row.model,"as_of":json.loads(row.snapshot_json)["as_of"],"snapshot":json.loads(row.snapshot_json),"result":json.loads(row.result_json) if row.result_json else None}
    def get_report(self,report_id):
        with session_scope(self.engine) as session:
            actor=self._actor(session);row=session.get(self.report_model,report_id)
            if row is None or row.owner_id!=actor.id or row.scope_role!=actor.role:raise GrowthError("报告不存在或无权访问。")
            return self._data(row)
    def claim(self,snapshot,model,retry=False):
        from datetime import date
        with session_scope(self.engine) as session:
            session.execute(text("BEGIN IMMEDIATE"));actor=self._actor(session)
            if snapshot["scope_role"]!=actor.role:raise GrowthError("权限已变化，请刷新后重试。")
            row=session.scalar(select(self.report_model).where(self.report_model.owner_id==actor.id,self.report_model.report_date==date.fromisoformat(snapshot["date"]),self.report_model.currency==snapshot["currency"],self.report_model.scope_role==actor.role))
            if row and (row.status=="complete" or (row.status=="pending" and utcnow()-row.updated_time<timedelta(minutes=5)) or (row.status=="failed" and not retry)):return None
            token=str(uuid4())
            values={"status":"pending","token":token,"snapshot_json":json.dumps(snapshot,ensure_ascii=False,default=str),"model":model,"updated_time":utcnow()}
            if row:
                for key,value in values.items():setattr(row,key,value)
            else:
                row=self.report_model(owner_id=actor.id,report_date=date.fromisoformat(snapshot["date"]),currency=snapshot["currency"],scope_role=actor.role,**values);session.add(row)
            session.flush();return row.id,token
    def finish(self,report_id,token,result=None):
        result=self.validate_result(json.dumps(result,ensure_ascii=False)) if result is not None else None
        with session_scope(self.engine) as session:
            session.execute(text("BEGIN IMMEDIATE"));actor=self._actor(session);row=session.get(self.report_model,report_id)
            if row is None or row.owner_id!=actor.id or row.scope_role!=actor.role or row.token!=token or row.status!="pending":raise GrowthError("日报任务已过期或权限已变化。")
            row.status="complete" if result is not None else "failed";row.result_json=json.dumps(result,ensure_ascii=False) if result is not None else None;row.updated_time=utcnow()
