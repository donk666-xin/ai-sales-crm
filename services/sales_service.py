"""Sales statistics over the current user's authorized customer records."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from domain.sales import FollowUpReminder, GroupStatistics, MonthlyStatistics, SalesMetrics, SalesSnapshot
from services.customer_service import CustomerError, CustomerService


class SalesService:
    def __init__(self, customers: CustomerService, *, reporting_timezone=None):
        self.customers = customers
        # None uses the OS local timezone, including historical DST rules.
        self.reporting_timezone = reporting_timezone

    @staticmethod
    def metrics(customers) -> SalesMetrics:
        won = [customer for customer in customers if customer.status == "成交"]
        return SalesMetrics(
            total=len(customers),
            wholesale=sum(customer.customer_type == "B端批发客户" for customer in customers),
            retail=sum(customer.customer_type == "C端零售客户" for customer in customers),
            won=len(won),
            deal_amount=sum((customer.deal_amount for customer in won if customer.deal_amount is not None), Decimal("0.00")),
            missing_deal_amount=sum(customer.deal_amount is None for customer in won),
            missing_closed_time=sum(customer.closed_time is None for customer in won),
        )

    @staticmethod
    def reminders(customers, now: datetime) -> tuple[FollowUpReminder, ...]:
        reminders = []
        for customer in customers:
            if customer.status in ("成交", "流失") or customer.customer_type == "无效客户":
                continue
            reference = customer.last_contact_time or customer.created_time
            if reference is None:
                continue
            elapsed = now - reference
            if elapsed >= timedelta(days=7):
                level = "沉睡客户"
            elif elapsed >= timedelta(days=3):
                level = "重点提醒"
            elif elapsed >= timedelta(hours=24):
                level = "提醒"
            else:
                continue
            reminders.append(FollowUpReminder(customer, level, elapsed, reference))
        return tuple(sorted(reminders, key=lambda item: (-item.elapsed.total_seconds(), item.customer.id)))

    def snapshot(self, year: int | None = None, *, now: datetime | None = None) -> SalesSnapshot:
        now = now or datetime.now(timezone.utc)
        if now.tzinfo is None or now.utcoffset() is None:
            raise CustomerError("统计时间须包含时区信息。")
        year = now.astimezone(self.reporting_timezone).year if year is None else year
        if type(year) is not int or not 1900 <= year <= 9999:
            raise CustomerError("统计年份须为 1900–9999。")
        customers = self.customers.list_customers()
        monthly = []
        created_groups, closed_groups = defaultdict(list), defaultdict(list)
        for customer in customers:
            if customer.created_time is not None:
                created = customer.created_time.astimezone(self.reporting_timezone)
                if created.year == year:
                    created_groups[created.month].append(customer)
            if customer.status == "成交" and customer.closed_time is not None:
                closed = customer.closed_time.astimezone(self.reporting_timezone)
                if closed.year == year:
                    closed_groups[closed.month].append(customer)
        for month in range(1, 13):
            acquired, closed = self.metrics(created_groups[month]), self.metrics(closed_groups[month])
            monthly.append(MonthlyStatistics(
                f"{year}-{month:02d}", acquired.total, acquired.wholesale, acquired.retail,
                closed.won, closed.deal_amount, closed.missing_deal_amount,
            ))

        def groups(field):
            grouped = defaultdict(list)
            for customer in customers:
                grouped[getattr(customer, field) or "（未填写）"].append(customer)
            return tuple(GroupStatistics(name, self.metrics(items)) for name, items in sorted(grouped.items(), key=lambda pair: (-len(pair[1]), pair[0])))

        return SalesSnapshot(
            generated_time=now, year=year, metrics=self.metrics(customers),
            reminders=self.reminders(customers, now), monthly=tuple(monthly),
            countries=groups("country"), sources=groups("source"),
        )
