"""以周一为一周起点，计算相对基准日的「本周 / 下周 / 下下周」标签。"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Union

DateLike = Union[date, datetime, str]


def to_date(value: DateLike) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


def week_start_monday(value: DateLike) -> date:
    current = to_date(value)
    return current - timedelta(days=current.weekday())


def calendar_weeks_after(base: DateLike, target: DateLike) -> int:
    base_start = week_start_monday(base)
    target_start = week_start_monday(target)
    return (target_start - base_start).days // 7


def format_relative_week_label(base: DateLike, target: DateLike) -> str:
    diff = calendar_weeks_after(base, target)
    if diff <= 0:
        return "本周"
    if diff == 1:
        return "下周"
    if diff == 2:
        return "下下周"
    return f"{diff}周后"


def build_display_slot(
    base: DateLike,
    time_slot: str,
    interview_date: DateLike,
) -> str:
    label = format_relative_week_label(base, interview_date)
    return f"{time_slot} ({label})"
