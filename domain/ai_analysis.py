"""Strict AI result contract, independent of Qt and database models."""

import json

AI_CUSTOMER_TYPES = ("B端批发", "C端零售", "无效客户")
AI_FIELDS = ("客户类型", "采购意向", "预计金额", "下一步动作")
MAX_CHAT_CHARACTERS = 30_000
MAX_RESPONSE_BYTES = 1_048_576
RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "客户类型": {"type": "string", "enum": list(AI_CUSTOMER_TYPES)},
        "采购意向": {"type": "string"},
        "预计金额": {"type": "string"},
        "下一步动作": {"type": "string"},
    },
    "required": list(AI_FIELDS),
    "additionalProperties": False,
}


class AIError(ValueError):
    """Sanitized error suitable for displaying without exposing provider payloads."""


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def validate_result(content: str) -> dict[str, str]:
    try:
        result = json.loads(content, object_pairs_hook=_unique_object)
        if not isinstance(result, dict) or set(result) != set(AI_FIELDS):
            raise ValueError
        if any(not isinstance(value, str) or not value.strip() or len(value) > 4000 for value in result.values()):
            raise ValueError
        result = {key: result[key].strip() for key in AI_FIELDS}
        if result["客户类型"] not in AI_CUSTOMER_TYPES:
            raise ValueError
        return result
    except (ValueError, TypeError, RecursionError):
        raise AIError("AI 返回格式不正确：需要四个非空文本字段及有效客户类型，请重试或检查模型配置。") from None
