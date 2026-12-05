"""Immutable sales metrics and follow-up reminders."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from domain.customers import CustomerData

REMINDER_LEVELS = ("提醒", "重点提醒", "沉睡客户")


@dataclass(frozen=True)
class SalesMetrics:
    total: int = 0
    wholesale: int = 0
    retail: int = 0
    won: int = 0
    deal_amount: Decimal = Decimal("0.00")
    missing_deal_amount: int = 0
    missing_closed_time: int = 0

    @property
    def conversion_rate(self) -> Decimal:
        return (Decimal(self.won) * 100 / self.total).quantize(Decimal("0.01")) if self.total else Decimal("0.00")


@dataclass(frozen=True)
class GroupStatistics:
    name: str
    metrics: SalesMetrics


@dataclass(frozen=True)
class MonthlyStatistics:
    month: str
    new_customers: int
    new_wholesale: int
    new_retail: int
    won: int
    deal_amount: Decimal
    missing_deal_amount: int


@dataclass(frozen=True)
class FollowUpReminder:
    customer: CustomerData
    level: str
    elapsed: timedelta
    reference_time: datetime


@dataclass(frozen=True)
class SalesSnapshot:
    generated_time: datetime
    year: int
    metrics: SalesMetrics
    reminders: tuple[FollowUpReminder, ...]
    monthly: tuple[MonthlyStatistics, ...]
    countries: tuple[GroupStatistics, ...]
    sources: tuple[GroupStatistics, ...]
