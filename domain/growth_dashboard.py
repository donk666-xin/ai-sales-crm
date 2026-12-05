"""Daily report schema and localized presentation."""
import json
from domain.ai_analysis import AIError,_unique_object
FIELDS=("今日情况","新增客户","广告表现","问题","优化建议","明日行动计划")
SCHEMA={"type":"object","properties":{k:{"type":"string"} for k in FIELDS},"required":list(FIELDS),"additionalProperties":False}
def validate_report(content):
    try:
        result=json.loads(content,object_pairs_hook=_unique_object)
        if not isinstance(result,dict) or set(result)!=set(FIELDS):raise ValueError
        if any(not isinstance(v,str) or not v.strip() or len(v)>5000 for v in result.values()):raise ValueError
        return {k:result[k].strip() for k in FIELDS}
    except (ValueError,TypeError,RecursionError):raise AIError("日报须包含今日情况、新增客户、广告表现、问题、优化建议、明日行动计划六个非空文本字段。") from None
