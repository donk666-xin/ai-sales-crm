"""Owner-scoped strategy storage with product revision checks."""
from dataclasses import asdict
import json
from uuid import UUID
from sqlalchemy import select, text
from database.db import session_scope
from database.models import User
from database.product_models import Product
from database.ad_strategy_models import AdStrategyPlan
from domain.ad_strategy import validate_strategy, render_report
from services.product_service import ProductService

class StrategyError(ValueError): pass

class AdStrategyService:
    def __init__(self, engine, actor): self.engine, self.actor = engine, actor

    def _actor(self, session):
        actor=session.get(User,self.actor.id)
        if actor is None or actor.role not in ("admin","sales"): raise StrategyError("登录身份已失效。")
        return actor

    @staticmethod
    def _data(row):
        return {key:getattr(row,key) for key in ("id","product_id","owner_id","created_by","product_revision","report_text","model","created_time")} | {
            "product_snapshot":json.loads(row.product_snapshot_json), "inputs":json.loads(row.input_json), "result":json.loads(row.result_json)}

    def list_plans(self):
        with session_scope(self.engine) as session:
            actor=self._actor(session)
            query=select(AdStrategyPlan)
            if actor.role!="admin": query=query.where(AdStrategyPlan.owner_id==actor.id)
            return [self._data(row) for row in session.scalars(query.order_by(AdStrategyPlan.id.desc()))]

    def get_plan(self, plan_id):
        with session_scope(self.engine) as session:
            actor=self._actor(session); row=session.get(AdStrategyPlan,plan_id)
            if row is None or (actor.role!="admin" and row.owner_id!=actor.id): raise StrategyError("方案不存在或无权访问。")
            return self._data(row)

    def save_plan(self, product_id, revision, inputs, result, model, request_id):
        inputs.validate()
        result=validate_strategy(json.dumps(result,ensure_ascii=False),inputs)
        try: UUID(request_id)
        except (ValueError,TypeError,AttributeError): raise StrategyError("方案标识无效。") from None
        if not isinstance(model,str) or not model.strip() or len(model)>200: raise StrategyError("模型名称无效。")
        with session_scope(self.engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            actor=self._actor(session)
            product=session.get(Product,product_id)
            if product is None or (actor.role!="admin" and product.owner_id!=actor.id): raise StrategyError("产品不存在或无权访问，方案未保存。")
            if product.revision!=revision: raise StrategyError("产品已修改，请重新生成方案。")
            existing=session.scalar(select(AdStrategyPlan).where(AdStrategyPlan.request_id==request_id))
            if existing is not None:
                if existing.created_by!=actor.id or existing.product_id!=product_id: raise StrategyError("方案标识冲突，请重新生成。")
                if existing.product_revision!=revision or json.loads(existing.input_json)!=asdict(inputs) or json.loads(existing.result_json)!=result or existing.model!=model.strip():
                    raise StrategyError("方案内容与已保存记录不一致，请重新生成。")
                return existing.id
            snapshot=asdict(ProductService._data(product))
            for key in ("analysis_json","analyzed_time"): snapshot.pop(key)
            snapshot["cost"]=str(snapshot["cost"]) if snapshot["cost"] is not None else None
            row=AdStrategyPlan(product_id=product_id,owner_id=product.owner_id,created_by=actor.id,
                request_id=request_id,product_revision=revision,product_snapshot_json=json.dumps(snapshot,ensure_ascii=False),
                input_json=json.dumps(asdict(inputs),ensure_ascii=False),result_json=json.dumps(result,ensure_ascii=False),
                report_text=render_report(product.name,inputs,result),model=model.strip())
            session.add(row);session.flush();return row.id
