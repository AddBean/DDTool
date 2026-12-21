from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

_FIELDS = (
    ("分钟", 0, 59),
    ("小时", 0, 23),
    ("日期", 1, 31),
    ("月份", 1, 12),
    ("星期", 0, 7),
)
_MONTH_NAMES = {name: index for index, name in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), start=1)}
_DAY_NAMES = {name: index for index, name in enumerate(("sun", "mon", "tue", "wed", "thu", "fri", "sat"))}
_WEEKDAY_LABELS = ("周日", "周一", "周二", "周三", "周四", "周五", "周六")


@dataclass(frozen=True, slots=True)
class CronExpression:
    """Standard 5-field cron: minute hour day-of-month month day-of-week."""

    minutes: frozenset[int]
    hours: frozenset[int]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]
    any_day: bool
    any_weekday: bool

    @classmethod
    def parse(cls, expression: str) -> "CronExpression":
        parts = (expression or "").split()
        if len(parts) != 5:
            raise ValueError("Cron 表达式需要 5 段：分 时 日 月 周。")
        values = []
        for raw, (label, low, high), names in zip(
            parts, _FIELDS, ({}, {}, {}, _MONTH_NAMES, _DAY_NAMES)
        ):
            values.append(_parse_field(raw.lower(), label, low, high, names))
        weekdays = frozenset(0 if day == 7 else day for day in values[4])
        return cls(values[0], values[1], values[2], values[3], weekdays,
                   parts[2] in {"*", "?"}, parts[4] in {"*", "?"})

    def _day_matches(self, moment: datetime) -> bool:
        day_hit = moment.day in self.days
        weekday_hit = (moment.isoweekday() % 7) in self.weekdays
        if self.any_day and self.any_weekday:
            return True
        if self.any_day:
            return weekday_hit
        if self.any_weekday:
            return day_hit
        return day_hit or weekday_hit

    def matches(self, moment: datetime) -> bool:
        return (moment.minute in self.minutes and moment.hour in self.hours
                and moment.month in self.months and self._day_matches(moment))

    def next_after(self, moment: datetime) -> datetime | None:
        current = moment.replace(second=0, microsecond=0) + timedelta(minutes=1)
        limit = current + timedelta(days=366 * 5)
        while current < limit:
            if current.month not in self.months or not self._day_matches(current):
                current = (current + timedelta(days=1)).replace(hour=0, minute=0)
                continue
            if current.hour not in self.hours:
                current = (current + timedelta(hours=1)).replace(minute=0)
                continue
            if current.minute not in self.minutes:
                current += timedelta(minutes=1)
                continue
            return current
        return None


def _parse_field(raw: str, label: str, low: int, high: int, names: dict[str, int]) -> frozenset[int]:
    def number(text: str) -> int:
        value = names.get(text)
        if value is None:
            if not text.isdigit():
                raise ValueError(f"{label}字段「{raw}」无效。")
            value = int(text)
        if not low <= value <= high:
            raise ValueError(f"{label}需在 {low}-{high} 之间。")
        return value

    result: set[int] = set()
    for item in raw.split(","):
        if not item:
            raise ValueError(f"{label}字段「{raw}」无效。")
        base, _, step_text = item.partition("/")
        step = 1
        if step_text:
            if not step_text.isdigit() or int(step_text) < 1:
                raise ValueError(f"{label}的步长「{step_text}」无效。")
            step = int(step_text)
        if base in {"*", "?"}:
            start, end = low, high
        elif "-" in base:
            first, _, last = base.partition("-")
            start, end = number(first), number(last)
            if start > end:
                raise ValueError(f"{label}范围「{base}」无效。")
        else:
            start = number(base)
            end = high if step_text else start
        result.update(range(start, end + 1, step))
    return frozenset(result)


def validate(expression: str) -> str:
    """Return a normalized expression, raising ValueError when invalid."""
    text = " ".join((expression or "").split())
    CronExpression.parse(text)
    return text


def next_runs(expression: str, count: int = 3, after: datetime | None = None) -> list[datetime]:
    cron = CronExpression.parse(expression)
    moment = after or datetime.now()
    runs: list[datetime] = []
    for _ in range(count):
        found = cron.next_after(moment)
        if found is None:
            break
        runs.append(found)
        moment = found
    return runs


def describe(expression: str) -> str:
    """Short human-readable summary for the common shapes produced by the schedule editor."""
    try:
        CronExpression.parse(expression)
    except ValueError:
        return ""
    minute, hour, day, month, weekday = expression.split()
    if hour == "*" and day == "*" and month == "*" and weekday == "*":
        if minute.startswith("*/"):
            return f"每 {minute[2:]} 分钟"
        if minute.isdigit():
            return f"每小时第 {int(minute)} 分"
    if minute.isdigit() and hour.isdigit() and month == "*":
        time = f"{int(hour):02d}:{int(minute):02d}"
        if day == "*" and weekday == "*":
            return f"每天 {time}"
        if day == "*" and all(part.isdigit() for part in weekday.split(",")):
            labels = "、".join(_WEEKDAY_LABELS[int(part) % 7] for part in weekday.split(","))
            return f"每{labels} {time}"
        if weekday == "*" and day.isdigit():
            return f"每月 {int(day)} 日 {time}"
    return f"Cron：{expression}"
