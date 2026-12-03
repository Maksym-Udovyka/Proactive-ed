"""Периоды статистики. Даты считаются в часовом поясе пользователя."""

import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.errors import ValidationError
from app.domain.models import DEFAULT_TIMEZONE, MAX_CUSTOM_DAYS, PeriodType

MIN_YEAR, MAX_YEAR = 2000, 2100


def get_zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TIMEZONE)


@dataclass(frozen=True)
class Period:
    type: PeriodType
    start: date | None  # обе границы включительно; None только для "all"
    end: date | None

    def contains(self, day: date | None) -> bool:
        if day is None:
            return False
        return self.start is None or self.start <= day <= self.end


def _date(name: str, value: str) -> date:
    try:
        result = date.fromisoformat(value)
    except ValueError:
        raise ValidationError(f"{name} must be a valid date in YYYY-MM-DD format")
    if not MIN_YEAR <= result.year <= MAX_YEAR:
        raise ValidationError(f"{name} year must be between {MIN_YEAR} and {MAX_YEAR}")
    return result


def parse_period(query, zone: ZoneInfo) -> Period:
    """period=day|week|month|all|custom; date задаёт опорный день, from и to - custom."""
    raw = query.get("period", PeriodType.WEEK.value)
    try:
        kind = PeriodType(raw)
    except ValueError:
        allowed = ", ".join(item.value for item in PeriodType)
        raise ValidationError(f"period must be one of: {allowed}")

    if kind is PeriodType.ALL:
        return Period(kind, None, None)
    if kind is PeriodType.CUSTOM:
        if not query.get("from") or not query.get("to"):
            raise ValidationError("from and to are required for a custom period")
        start, end = _date("from", query["from"]), _date("to", query["to"])
        if start > end:
            raise ValidationError("from must not be later than to")
        if (end - start).days >= MAX_CUSTOM_DAYS:
            raise ValidationError(f"period must be at most {MAX_CUSTOM_DAYS} days")
        return Period(kind, start, end)

    day = _date("date", query["date"]) if query.get("date") else datetime.now(zone).date()
    if kind is PeriodType.DAY:
        return Period(kind, day, day)
    if kind is PeriodType.WEEK:  # неделя с понедельника
        start = day - timedelta(days=day.weekday())
        return Period(kind, start, start + timedelta(days=6))
    last = calendar.monthrange(day.year, day.month)[1]
    return Period(kind, day.replace(day=1), day.replace(day=last))
