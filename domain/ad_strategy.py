"""Strict budgets, allocation and marketing report contract."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import json
from domain.ai_analysis import AIError, _unique_object

OBJECTIVES = ("Messages", "Leads", "Sales")
CUSTOMER_TYPES = ("B端批发客户", "C端零售客户")
CURRENCIES = ("USD", "EUR", "CNY", "GBP")
FORMATS = ("视频", "图片", "轮播")

def obj(properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}

TEXT = {"type": "string"}
SCHEMA = obj({"广告目标": {"type": "string", "enum": list(OBJECTIVES)}, "目标理由": TEXT,
    "素材比例": obj({key: {"type": "integer", "minimum": 0, "maximum": 100} for key in FORMATS}),
    "素材建议": TEXT,
    "测试方案": obj({"预算分": {"type": "integer", "minimum": 1}, "周期天数": {"type": "integer", "minimum": 1, "maximum": 90}, "测试变量": TEXT, "执行步骤": TEXT, "评估与停止条件": TEXT}),
    "假设与限制": TEXT})

@dataclass(frozen=True)
class StrategyInput:
    market: str
    customer_type: str
    budget_minor: int
    currency: str

    def validate(self):
        if not isinstance(self.market, str) or not self.market.strip() or len(self.market)>200:
            raise AIError("请输入目标市场（1–200字符）。")
        if self.customer_type not in CUSTOMER_TYPES or self.currency not in CURRENCIES:
            raise AIError("请选择有效的客户类型和预算币种。")
        if type(self.budget_minor) is not int or not 1 <= self.budget_minor <= 99999999999:
            raise AIError("总预算须大于0，上限999999999.99，最多两位小数。")
        return self

def budget_to_minor(value):
    try:
        amount = Decimal(value)
        if not amount.is_finite() or not 0 < amount <= Decimal("999999999.99") or amount != amount.quantize(Decimal("0.01")):
            raise ValueError
        return int(amount*100)
    except (InvalidOperation, ValueError, TypeError):
        raise AIError("总预算须大于0，最多两位小数。") from None

def validate_strategy(content, inputs=None):
    try:
        result = json.loads(content, object_pairs_hook=_unique_object)
        if not isinstance(result, dict) or set(result)!=set(SCHEMA["properties"]): raise ValueError
        if result["广告目标"] not in OBJECTIVES: raise ValueError
        ratios = result["素材比例"]
        if not isinstance(ratios, dict) or set(ratios)!=set(FORMATS): raise ValueError
        if any(type(v) is not int or not 0<=v<=100 for v in ratios.values()) or sum(ratios.values())!=100: raise ValueError
        test = result["测试方案"]
        if not isinstance(test, dict) or set(test)!=set(SCHEMA["properties"]["测试方案"]["properties"]): raise ValueError
        if type(test["预算分"]) is not int or not 1<=test["预算分"]<=99999999999: raise ValueError
        if type(test["周期天数"]) is not int or not 1<=test["周期天数"]<=90: raise ValueError
        texts = [result[k] for k in ("目标理由", "素材建议", "假设与限制")] + [test[k] for k in ("测试变量", "执行步骤", "评估与停止条件")]
        if any(not isinstance(v,str) or not v.strip() or len(v)>4000 for v in texts): raise ValueError
        if inputs is not None:
            inputs.validate()
            if test["预算分"] > inputs.budget_minor: raise ValueError
        return result
    except (ValueError, TypeError, RecursionError, KeyError):
        raise AIError("方案格式或预算不正确：目标须为Messages/Leads/Sales，素材比例合计100%，测试预算不得超过输入总预算。") from None

def render_report(product_name, inputs, result):
    result = validate_strategy(json.dumps(result,ensure_ascii=False), inputs)
    test = result["测试方案"]
    formats = " / ".join(f"{key}{result['素材比例'][key]}%" for key in FORMATS)
    return (f"AI广告策略建议报告\n产品：{product_name}\n目标市场：{inputs.market}\n客户类型：{inputs.customer_type}\n"
        f"总预算上限：{inputs.currency} {Decimal(inputs.budget_minor)/100:.2f}\n\n"
        f"广告目标建议：{result['广告目标']}\n{result['目标理由']}\n\n素材预算分配：{formats}\n{result['素材建议']}\n\n"
        f"测试预算：{inputs.currency} {Decimal(test['预算分'])/100:.2f}（全周期总额）\n测试周期：{test['周期天数']}天\n"
        f"测试变量：{test['测试变量']}\n执行步骤：{test['执行步骤']}\n评估与停止条件：{test['评估与停止条件']}\n\n"
        f"假设与限制：{result['假设与限制']}\n\n本报告仅供辅助决策，不操作Facebook账户。目标名称为业务建议标签，实际设置以广告后台为准。")
