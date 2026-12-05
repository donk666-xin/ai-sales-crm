"""Product inputs and AI output contract."""
from dataclasses import dataclass
from decimal import Decimal
import json
from domain.ai_analysis import AIError, _unique_object

PRODUCT_FIELDS = {
    "name": "产品名称", "category": "产品分类", "price_range": "价格区间（含币种）",
    "target_market": "目标市场", "features": "产品特点", "customer_type": "适合客户类型",
    "keywords": "关键词", "image_path": "产品图片路径", "notes": "备注",
}
PRODUCT_TYPES = ("B端批发客户", "C端零售客户", "B端和C端客户")
ANALYSIS_FIELDS = ("目标市场建议", "客户画像", "推荐广告形式", "推荐内容方向", "销售卖点")
PRODUCT_SCHEMA = {"type": "object", "properties": {k: {"type": "string"} for k in ANALYSIS_FIELDS}, "required": list(ANALYSIS_FIELDS), "additionalProperties": False}

@dataclass(frozen=True)
class ProductDraft:
    name: str
    category: str = ""
    price_range: str = ""
    cost: Decimal | None = None
    target_market: str = ""
    features: str = ""
    customer_type: str = "B端和C端客户"
    keywords: str = ""
    image_path: str = ""
    notes: str = ""

@dataclass(frozen=True)
class ProductData(ProductDraft):
    id: int = 0
    owner_id: int = 0
    revision: int = 1
    analysis_json: str | None = None
    analyzed_time: object = None

def validate_product_analysis(content):
    try:
        result = json.loads(content, object_pairs_hook=_unique_object)
        if not isinstance(result, dict) or set(result) != set(ANALYSIS_FIELDS):
            raise ValueError
        if any(not isinstance(v, str) or not v.strip() or len(v) > 4000 for v in result.values()):
            raise ValueError
        return {k: result[k].strip() for k in ANALYSIS_FIELDS}
    except (ValueError, TypeError, RecursionError):
        raise AIError("产品分析格式不正确，需要五个非空文本字段，请重试。") from None
