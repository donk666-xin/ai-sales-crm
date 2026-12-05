"""Product persistence and owner authorization; no Qt dependency."""
from dataclasses import asdict
from decimal import Decimal, InvalidOperation
import json
from sqlalchemy import select, update, delete
from database.db import session_scope
from database.models import User
from database.product_models import Product, utcnow
from domain.products import PRODUCT_FIELDS, PRODUCT_TYPES, ProductDraft, ProductData, validate_product_analysis

class ProductError(ValueError):
    pass

class ProductService:
    def __init__(self, engine, actor):
        self.engine, self.actor = engine, actor

    def _scope(self, session):
        actor = session.get(User, self.actor.id)
        if actor is None or actor.role not in ("admin", "sales"):
            raise ProductError("登录身份已失效，请重新登录。")
        return [] if actor.role == "admin" else [Product.owner_id == actor.id]

    @staticmethod
    def _data(row):
        return ProductData(**{key: getattr(row, key) for key in PRODUCT_FIELDS}, cost=Decimal(row.cost)/100 if row.cost is not None else None, id=row.id, owner_id=row.owner_id, revision=row.revision, analysis_json=row.analysis_json, analyzed_time=row.analyzed_time)

    @staticmethod
    def validate(draft):
        if not isinstance(draft, ProductDraft):
            raise ProductError("产品数据格式不正确。")
        values = asdict(draft)
        values = {key: values[key] for key in (*PRODUCT_FIELDS, "cost")}
        for key, label in PRODUCT_FIELDS.items():
            value = values[key]
            limit = 4000 if key in ("features", "notes") else 1000 if key == "image_path" else 500
            if not isinstance(value, str) or len(value) > limit or any(ord(c)<32 and c not in "\n\r\t" for c in value):
                raise ProductError(f"{label}格式不正确或超过 {limit} 字符。")
            values[key] = value.strip()
        if not values["name"]:
            raise ProductError("请输入产品名称。")
        if values["customer_type"] not in PRODUCT_TYPES:
            raise ProductError("请选择有效的适合客户类型。")
        if draft.cost is not None:
            try:
                cost = Decimal(str(draft.cost))
                if not cost.is_finite() or not 0 <= cost <= Decimal("999999999.99") or cost != cost.quantize(Decimal("0.01")):
                    raise ValueError
                values["cost"] = int(cost * 100)
            except (ValueError, InvalidOperation):
                raise ProductError("成本须为非负金额，最多两位小数，上限999999999.99。") from None
        return values

    def list_products(self):
        with session_scope(self.engine) as session:
            return [self._data(row) for row in session.scalars(select(Product).where(*self._scope(session)).order_by(Product.id.desc()))]

    def get_product(self, product_id):
        with session_scope(self.engine) as session:
            row = session.scalar(select(Product).where(Product.id == product_id, *self._scope(session)))
            if row is None:
                raise ProductError("产品不存在或无权访问。")
            return self._data(row)

    def create_product(self, draft):
        values = self.validate(draft)
        with session_scope(self.engine) as session:
            self._scope(session)
            row = Product(**values, owner_id=self.actor.id)
            session.add(row)
            session.flush()
            return self._data(row)

    def update_product(self, product_id, revision, draft):
        values = self.validate(draft)
        with session_scope(self.engine) as session:
            result = session.execute(update(Product).where(Product.id==product_id, Product.revision==revision, *self._scope(session)).values(**values, revision=revision+1, analysis_json=None, analyzed_time=None, updated_time=utcnow()))
            if result.rowcount != 1:
                raise ProductError("产品已更新、已删除或无权访问，请刷新后重试。")

    def delete_product(self, product_id):
        with session_scope(self.engine) as session:
            result = session.execute(delete(Product).where(Product.id==product_id, *self._scope(session)))
            if result.rowcount != 1:
                raise ProductError("产品不存在或无权访问。")

    def save_analysis(self, product_id, revision, result):
        result = validate_product_analysis(json.dumps(result, ensure_ascii=False))
        with session_scope(self.engine) as session:
            changed = session.execute(update(Product).where(Product.id==product_id, Product.revision==revision, *self._scope(session)).values(analysis_json=json.dumps(result, ensure_ascii=False), analyzed_time=utcnow()))
            if changed.rowcount != 1:
                raise ProductError("产品已修改、已删除或无权访问，分析未保存，请重新分析。")
