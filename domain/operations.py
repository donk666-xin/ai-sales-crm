"""Structured daily work plans, with references checked against their snapshot."""
import json
from domain.ai_analysis import AIError, _unique_object

SECTIONS = {"今日重点客户": "customers", "推荐跟进对象": "followups",
            "推荐推广产品": "products", "建议调整广告方向": "ads"}
ITEM_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "integer"}, "reason": {"type": "string"}, "action": {"type": "string"}},
    "required": ["id", "reason", "action"], "additionalProperties": False}
SCHEMA = {"type": "object", "properties": {
    k: {"type": "array", "items": ITEM_SCHEMA, "maxItems": 10} for k in SECTIONS},
    "required": list(SECTIONS), "additionalProperties": False}


def validate_plan(content):
    try:
        result = json.loads(content, object_pairs_hook=_unique_object)
        if not isinstance(result, dict) or set(result) != set(SECTIONS):
            raise ValueError
        for rows in result.values():
            if not isinstance(rows, list) or len(rows) > 10:
                raise ValueError
            seen = set()
            for row in rows:
                if not isinstance(row, dict) or set(row) != {"id", "reason", "action"}:
                    raise ValueError
                if type(row["id"]) is not int or row["id"] <= 0 or row["id"] in seen:
                    raise ValueError
                seen.add(row["id"])
                for key in ("reason", "action"):
                    if not isinstance(row[key], str) or not row[key].strip() or len(row[key]) > 1500:
                        raise ValueError
                    row[key] = row[key].strip()
        return result
    except (ValueError, TypeError, RecursionError):
        raise AIError("运营计划须包含四类任务，每项提供有效ID、依据和建议动作。") from None


def validate_references(result, snapshot):
    for label, key in SECTIONS.items():
        allowed = {r["id"] for r in snapshot[key]}
        if any(row["id"] not in allowed for row in result[label]):
            raise AIError("AI返回了不在本次候选数据中的对象，计划未保存，请重试。")
