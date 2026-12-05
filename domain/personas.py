"""Versioned structured audience suggestion contract."""
import json
from domain.ai_analysis import AIError, _unique_object

PERSONA_FIELDS = {
    "C端画像": ("国家", "年龄", "性别", "兴趣方向", "购买场景", "消费特点"),
    "B端画像": ("采购类型", "行业", "店铺类型", "采购关键词"),
}
PERSONA_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": list(PERSONA_FIELDS),
    "properties": {group: {"type": "object", "additionalProperties": False,
        "required": list(fields), "properties": {key: {"type": "string"} for key in fields}}
        for group, fields in PERSONA_FIELDS.items()},
}

def validate_persona(content):
    try:
        result = json.loads(content, object_pairs_hook=_unique_object)
        if not isinstance(result, dict) or set(result) != set(PERSONA_FIELDS):
            raise ValueError
        output = {}
        for group, fields in PERSONA_FIELDS.items():
            values = result[group]
            if not isinstance(values, dict) or set(values) != set(fields):
                raise ValueError
            if any(not isinstance(v, str) or not v.strip() or len(v)>4000 for v in values.values()):
                raise ValueError
            output[group] = {key: values[key].strip() for key in fields}
        return output
    except (ValueError, TypeError, RecursionError):
        raise AIError("画像格式不正确：需要C端六个字段、B端四个字段，且均为非空文本。") from None
