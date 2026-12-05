"""Manual advertising statistics and exact financial arithmetic."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
import json
from domain.ai_analysis import AIError, _unique_object

CURRENCIES = ("USD", "EUR", "CNY", "GBP")
METRIC_LABELS = ("CPC", "CTR", "咨询成本", "成交成本", "ROI")
AI_FIELDS = ("表现诊断", "优化建议", "验证计划")
AI_SCHEMA = {"type": "object", "properties": {k: {"type": "string"} for k in AI_FIELDS}, "required": list(AI_FIELDS), "additionalProperties": False}
METRIC_NOTE = "CPC=花费/点击；CTR=点击/展示×100%；咨询成本=花费/咨询；成交成本=花费/成交；ROI=(成交金额−花费)/花费×100%。分母为0显示—。ROI未扣商品成本等，不代表净利润。"

class PerformanceError(ValueError): pass

@dataclass(frozen=True)
class PerformanceDraft:
    name: str
    report_date: date
    country: str
    product_id: int
    spend: Decimal
    impressions: int
    clicks: int
    inquiries: int
    deals: int
    revenue: Decimal
    currency: str = "USD"

def money_minor(value):
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or not 0<=amount<=Decimal("999999999.99") or amount!=amount.quantize(Decimal("0.01")): raise ValueError
        return int(amount*100)
    except (ValueError,InvalidOperation,TypeError):
        raise PerformanceError("金额须为非负数字，最多两位小数，上限999999999.99。") from None

def validate_draft(draft):
    if not isinstance(draft,PerformanceDraft): raise PerformanceError("广告数据格式不正确。")
    for text in (draft.name,draft.country):
        if not isinstance(text,str) or not text.strip() or len(text)>200 or any(ord(c)<32 for c in text): raise PerformanceError("广告名称和国家必填，各最多200字符。")
    if type(draft.report_date) is not date or draft.report_date>date.today(): raise PerformanceError("请选择有效日期，不能录入未来数据。")
    if type(draft.product_id) is not int or draft.product_id<=0: raise PerformanceError("请选择产品。")
    if draft.currency not in CURRENCIES: raise PerformanceError("请选择有效币种。")
    for value in (draft.impressions,draft.clicks,draft.inquiries,draft.deals):
        if type(value) is not int or not 0<=value<=2147483647: raise PerformanceError("次数必须是0–2147483647之间的整数。")
    return {"name":draft.name.strip(),"report_date":draft.report_date,"country":draft.country.strip(),
        "spend_minor":money_minor(draft.spend),"revenue_minor":money_minor(draft.revenue),
        "impressions":draft.impressions,"clicks":draft.clicks,"inquiries":draft.inquiries,"deals":draft.deals,"currency":draft.currency}

def metrics(row):
    def divide(n,d): return None if d==0 else Decimal(n)/Decimal(d)
    return {"CPC":divide(Decimal(row["spend_minor"])/100,row["clicks"]),
        "CTR":divide(row["clicks"]*100,row["impressions"]),
        "咨询成本":divide(Decimal(row["spend_minor"])/100,row["inquiries"]),
        "成交成本":divide(Decimal(row["spend_minor"])/100,row["deals"]),
        "ROI":divide((row["revenue_minor"]-row["spend_minor"])*100,row["spend_minor"])}

def metric_text(value,percent=False):
    return "—" if value is None else f"{value:.2f}"+("%" if percent else "")

def validate_analysis(content):
    try:
        result=json.loads(content,object_pairs_hook=_unique_object)
        if not isinstance(result,dict) or set(result)!=set(AI_FIELDS): raise ValueError
        if any(not isinstance(v,str) or not v.strip() or len(v)>5000 for v in result.values()): raise ValueError
        return {k:result[k].strip() for k in AI_FIELDS}
    except (ValueError,TypeError,RecursionError):
        raise AIError("广告优化分析须包含表现诊断、优化建议、验证计划三个非空文本字段。") from None
