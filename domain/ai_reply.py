"""Sales reply inputs and explicit B2B/B2C scenario instructions."""

from dataclasses import dataclass
import json
import re

from domain.ai_analysis import AIError, _unique_object

REPLY_TEMPLATES = {
    "B端批发客户": {
        "询问数量": "Ask the intended order quantity and variant breakdown, focusing on wholesale requirements. Do not invent a minimum order quantity.",
        "询问市场": "Ask the target country or market and sales channel (such as retail stores or online resale) to understand wholesale needs.",
        "发送目录": "Offer to share the relevant product catalog and ask which styles or categories interest them. Never claim a catalog is attached or has been sent, and never invent a catalog URL.",
        "推进报价": "Move toward a wholesale quotation: confirm missing quantity, specifications and destination. Use only prices and terms explicitly stated by the seller; do not invent a quote or confuse a customer's budget with a seller's price.",
    },
    "C端零售客户": {
        "介绍产品": "Introduce the product category in a friendly way using only known product facts, and ask about the customer's preferences. Do not invent materials, features, stock or warranties.",
        "回答价格": "Answer a retail price question using an explicit seller price and currency only if present. Otherwise ask for the relevant model or size so the price can be confirmed. Do not invent prices, discounts or free shipping; a customer's proposed price is not an approved price.",
        "引导购买": "Guide the customer toward the next purchase step by confirming model, variant and delivery destination. Only use a checkout link if the seller explicitly provided it; otherwise offer to confirm order details. Do not claim an order is placed or payment received.",
    },
}
REPLY_SCHEMA = {
    "type": "object", "properties": {"reply": {"type": "string"}},
    "required": ["reply"], "additionalProperties": False,
}


@dataclass(frozen=True)
class ReplyDraft:
    chat_history: str
    customer_type: str
    product_category: str
    template: str


def validate_reply(content: str) -> str:
    try:
        result = json.loads(content, object_pairs_hook=_unique_object)
        if not isinstance(result, dict) or set(result) != {"reply"}:
            raise ValueError
        reply = result["reply"]
        if not isinstance(reply, str) or not 1 <= len(reply.strip()) <= 6000:
            raise ValueError
        reply = reply.strip()
        if not re.search(r"[A-Za-z]", reply) or re.search(r"[\u3400-\u9fff\uf900-\ufaff]", reply):
            raise AIError("AI 未返回英文回复，请重新生成。")
        if any(ord(char) < 32 and char not in "\n\r\t" for char in reply):
            raise ValueError
        return reply
    except (ValueError, TypeError, RecursionError) as exc:
        if isinstance(exc, AIError):
            raise
        raise AIError("AI 回复格式不正确或内容为空，请重新生成。") from None
