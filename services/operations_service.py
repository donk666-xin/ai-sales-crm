"""Authorized daily task candidates and immutable AI plan history."""
from datetime import datetime, timedelta
from decimal import Decimal
import json
from database.db import session_scope
from database.operations_models import OperationsPlan
from domain.ad_performance import metrics
from domain.operations import validate_plan, validate_references
from services.growth_dashboard_service import GrowthDashboardService, GrowthError
from services.customer_service import CustomerService
from services.product_service import ProductService
from services.ad_performance_service import AdPerformanceService
from services.sales_service import SalesService

TOTAL_FIELDS = ("spend_minor", "revenue_minor", "impressions", "clicks", "inquiries", "deals")


def period_totals(rows):
    totals = {key: sum(r[key] for r in rows) for key in TOTAL_FIELDS}
    totals["days_recorded"] = len({r["report_date"] for r in rows})
    totals["metrics"] = metrics(totals)
    return totals


def comparison(rows, split):
    previous = period_totals([r for r in rows if r["report_date"] < split])
    recent = period_totals([r for r in rows if r["report_date"] >= split])
    old, new = previous["metrics"]["ROI"], recent["metrics"]["ROI"]
    delta = new - old if old is not None and new is not None else None
    if delta is not None and delta < 0:
        action = "已录入数据ROI下降；核对数据完整性后，小预算测试新素材，一次改变一个变量。"
    elif recent["clicks"] and not recent["inquiries"]:
        action = "有点击但无咨询；检查落地页、WhatsApp入口和素材与受众是否匹配。"
    elif recent["inquiries"] and not recent["deals"]:
        action = "有咨询但无成交；核对成交延迟并检查响应速度、报价及跟进流程。"
    else:
        action = "核对录入完整性，保持小规模测试并观察咨询与成交变化。"
    return {"previous": previous, "recent": recent, "roi_change_pp": delta, "action": action}


class OperationsService(GrowthDashboardService):
    report_model = OperationsPlan
    validate_result = staticmethod(validate_plan)

    def snapshot(self, currency="USD", now=None):
        now = now or datetime.now().astimezone()
        if now.tzinfo is None or now.utcoffset() is None:
            raise GrowthError("计划时间须包含时区。")
        with session_scope(self.engine) as session:
            role = self._actor(session).role
        customers = CustomerService(self.engine, self.actor).list_customers()
        active = [c for c in customers if c.status not in ("成交", "流失") and c.customer_type != "无效客户"]
        reminders = SalesService.reminders(active, now)
        levels = {r.customer.id: r.level for r in reminders}

        def customer_row(c):
            reference = c.last_contact_time or c.created_time
            hours = max(0, int((now - reference).total_seconds() // 3600)) if reference else None
            action = ("确认报价反馈、数量与采购时间，约定下一次沟通。" if c.status in ("报价中", "谈判中") else
                      "询问近期采购需求，准备匹配兴趣的新品目录供人工发送。" if c.customer_type == "B端批发客户" else
                      "确认使用场景与产品偏好，准备产品介绍和购买指引。")
            return {"id": c.id, "name": c.name, "country": c.country, "customer_type": c.customer_type,
                    "status": c.status, "product_interest": c.product_interest,
                    "estimated_amount": str(c.estimated_order_amount), "elapsed_hours": hours,
                    "reference": "最后联系时间" if c.last_contact_time else "创建时间（从未记录联系）",
                    "level": levels.get(c.id, "待安排"), "action": action}

        focus = [c for c in active if c.id in levels or c.status in ("新客户", "报价中", "谈判中")]
        focus.sort(key=lambda c: (-{"沉睡客户": 3, "重点提醒": 2, "提醒": 1}.get(levels.get(c.id), 0),
                                  -int(c.status in ("报价中", "谈判中")), -c.estimated_order_amount, c.id))
        day = now.date()
        start, split, end = day - timedelta(days=14), day - timedelta(days=7), day - timedelta(days=1)
        records = AdPerformanceService(self.engine, self.actor).list_records(start, end, currency)
        groups = {}
        for row in records:
            key = (row["owner_id"], row["name"], row["country"], row["product_key"])
            groups.setdefault(key, []).append(row)
        ads = []
        for rows in groups.values():
            first = rows[0]
            ads.append({"id": first["id"], "name": first["name"], "country": first["country"],
                        "product_name": first["product_name"], **comparison(rows, split)})
        ads.sort(key=lambda r: (r["roi_change_pp"] is None,
                               r["roi_change_pp"] if r["roi_change_pp"] is not None else Decimal(0),
                               -r["recent"]["spend_minor"], r["id"]))
        products = []
        for p in ProductService(self.engine, self.actor).list_products():
            stats = comparison([r for r in records if r["product_id"] == p.id], split)
            roi = stats["recent"]["metrics"]["ROI"]
            action = ("广告ROI为正，可优先准备匹配目标市场的素材，先验证再扩量。" if roi is not None and roi > 0 else
                      "暂不扩量；先检查广告成本、素材与询盘转化。" if roi is not None else
                      "广告数据不足；补充产品卖点、目标市场后进行小规模验证。")
            if stats["roi_change_pp"] is not None and stats["roi_change_pp"] < 0:
                action = "广告ROI下降；先验证新素材与转化流程，再决定是否增加推广。"
            products.append({"id": p.id, "name": p.name, "category": p.category, "target_market": p.target_market,
                             "features": p.features, "customer_type": p.customer_type,
                             **stats, "action": action})
        products.sort(key=lambda r: (r["recent"]["metrics"]["ROI"] is None,
                                     -(r["recent"]["metrics"]["ROI"] or Decimal(0)), r["id"]))
        with session_scope(self.engine) as session:
            if self._actor(session).role != role:
                raise GrowthError("权限已变化，请刷新。")
        return {"as_of": now.isoformat(), "date": day.isoformat(), "currency": currency, "scope_role": role,
                "period_previous": f"{start} 至 {split-timedelta(days=1)}", "period_recent": f"{split} 至 {end}",
                "counts": {"customers": len(focus), "followups": len(reminders), "products": len(products), "ads": len(ads)},
                "customers": [customer_row(c) for c in focus[:30]],
                "followups": [customer_row(r.customer) for r in reminders[:30]],
                "products": products[:20], "ads": ads[:30],
                "notes": "客户候选每类最多30、产品20、广告30；AI每类最多10。相邻完整7天仅统计已录入数据，缺失日期不视为零。ROI未扣成本。预计订单金额不是实际价值，CRM未标币种，不与广告合算。"}

    def finish(self, report_id, token, result=None):
        if result is not None:
            result = validate_plan(json.dumps(result, ensure_ascii=False))
            validate_references(result, self.get_report(report_id)["snapshot"])
        return super().finish(report_id, token, result)
