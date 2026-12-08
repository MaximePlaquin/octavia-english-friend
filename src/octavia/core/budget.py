"""Budget policy in €: pure functions, no I/O (easy to test).

Rule: a call is allowed only if   spent + worst_case(next call) <= cap   (daily AND monthly).
Checking the *worst case before* the call means a cap can never be overshot.
"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

Decision = Literal["allow", "degrade", "refuse"]


@dataclass(frozen=True)
class Caps:
    daily_micros: int
    monthly_micros: int
    degraded_ratio: float

    @classmethod
    def from_eur(cls, daily: float, monthly: float, ratio: float) -> "Caps":
        return cls(round(daily * 1_000_000), round(monthly * 1_000_000), ratio)


def decide(spent_day: int, spent_month: int, worst_case: int, caps: Caps) -> Decision:
    if spent_day + worst_case > caps.daily_micros or spent_month + worst_case > caps.monthly_micros:
        return "refuse"
    if (
        spent_day >= caps.degraded_ratio * caps.daily_micros
        or spent_month >= caps.degraded_ratio * caps.monthly_micros
    ):
        return "degrade"
    return "allow"


def day_bounds(now: datetime, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """[start, end) of the local day containing `now` (handles DST via the timezone)."""
    local = now.astimezone(tz)
    start = datetime.combine(local.date(), time.min, tzinfo=tz)
    end = datetime.combine(local.date() + timedelta(days=1), time.min, tzinfo=tz)
    return start, end


def month_bounds(now: datetime, tz: ZoneInfo) -> tuple[datetime, datetime]:
    local = now.astimezone(tz)
    start = datetime(local.year, local.month, 1, tzinfo=tz)
    end = (
        datetime(local.year + 1, 1, 1, tzinfo=tz)
        if local.month == 12
        else datetime(local.year, local.month + 1, 1, tzinfo=tz)
    )
    return start, end
