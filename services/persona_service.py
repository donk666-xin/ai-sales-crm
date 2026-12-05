"""Transactional history and permission-scoped links to CRM customers."""
from dataclasses import asdict
import json
from sqlalchemy import select, delete, text
from database.db import session_scope
from database.models import User, Customer
from database.product_models import Product
from database.persona_models import PersonaAnalysis, PersonaCustomer
from domain.personas import validate_persona
from services.product_service import ProductService

class PersonaError(ValueError):
    pass

class PersonaService:
    def __init__(self, engine, actor):
        self.engine, self.actor = engine, actor

    def _actor(self, session):
        actor = session.get(User, self.actor.id)
        if actor is None or actor.role not in ("admin", "sales"):
            raise PersonaError("登录身份已失效，请重新登录。")
        return actor

    def _history(self, session, analysis_id):
        actor = self._actor(session)
        row = session.get(PersonaAnalysis, analysis_id)
        if row is None or (actor.role != "admin" and row.owner_id != actor.id):
            raise PersonaError("画像不存在或无权访问。")
        return row

    def _customer(self, session, customer_id):
        actor = self._actor(session)
        row = session.get(Customer, customer_id)
        if row is None or (actor.role != "admin" and row.owner_id != actor.id):
            raise PersonaError("客户不存在或无权访问。")
        return row

    @staticmethod
    def _data(row):
        return {key: getattr(row, key) for key in ("id", "product_id", "owner_id", "created_by", "product_revision", "model", "schema_version", "created_time")} | {
            "product_snapshot": json.loads(row.product_snapshot_json), "result": json.loads(row.result_json)}

    def save_analysis(self, product_id, revision, result, model):
        normalized = validate_persona(json.dumps(result, ensure_ascii=False))
        if not isinstance(model, str) or not model.strip() or len(model)>200:
            raise PersonaError("模型名称无效。")
        with session_scope(self.engine) as session:
            # Keep revision check and snapshot insert atomic across app instances.
            session.execute(text("BEGIN IMMEDIATE"))
            actor = self._actor(session)
            product = session.get(Product, product_id)
            if product is None or (actor.role != "admin" and product.owner_id != actor.id):
                raise PersonaError("产品不存在或无权访问，画像未保存。")
            if product.revision != revision:
                raise PersonaError("产品已修改，画像未保存，请重新分析。")
            snapshot = asdict(ProductService._data(product))
            for key in ("analysis_json", "analyzed_time"):
                snapshot.pop(key)
            snapshot["cost"] = str(snapshot["cost"]) if snapshot["cost"] is not None else None
            row = PersonaAnalysis(product_id=product.id, owner_id=product.owner_id, created_by=actor.id,
                product_revision=revision, product_snapshot_json=json.dumps(snapshot, ensure_ascii=False),
                result_json=json.dumps(normalized, ensure_ascii=False), model=model.strip())
            session.add(row)
            session.flush()
            return row.id

    def list_history(self, product_id=None, customer_id=None):
        with session_scope(self.engine) as session:
            actor = self._actor(session)
            query = select(PersonaAnalysis)
            if actor.role != "admin":
                query = query.where(PersonaAnalysis.owner_id == actor.id)
            if product_id is not None:
                query = query.where(PersonaAnalysis.product_id == product_id)
            if customer_id is not None:
                self._customer(session, customer_id)
                query = query.join(PersonaCustomer).where(PersonaCustomer.customer_id == customer_id)
            return [self._data(row) for row in session.scalars(query.order_by(PersonaAnalysis.id.desc()))]

    def get_analysis(self, analysis_id):
        with session_scope(self.engine) as session:
            return self._data(self._history(session, analysis_id))

    def linked_customers(self, analysis_id):
        with session_scope(self.engine) as session:
            self._history(session, analysis_id)
            actor = self._actor(session)
            query = select(Customer).join(PersonaCustomer, Customer.id == PersonaCustomer.customer_id).where(PersonaCustomer.analysis_id == analysis_id)
            if actor.role != "admin":
                query = query.where(Customer.owner_id == actor.id)
            return [{"id": row.id, "name": row.name} for row in session.scalars(query.order_by(Customer.id))]

    def link_customer(self, analysis_id, customer_id):
        with session_scope(self.engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            self._history(session, analysis_id)
            self._customer(session, customer_id)
            if session.get(PersonaCustomer, (analysis_id, customer_id)) is None:
                session.add(PersonaCustomer(analysis_id=analysis_id, customer_id=customer_id))

    def unlink_customer(self, analysis_id, customer_id):
        with session_scope(self.engine) as session:
            self._history(session, analysis_id)
            self._customer(session, customer_id)
            session.execute(delete(PersonaCustomer).where(PersonaCustomer.analysis_id == analysis_id, PersonaCustomer.customer_id == customer_id))
