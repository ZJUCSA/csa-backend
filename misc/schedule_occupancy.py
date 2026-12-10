"""统计已有排班对各时段的占用，供后补排班扣减剩余容量。"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Dict, Optional, Sequence

from sqlalchemy.orm import Session, joinedload

from misc.schedule_conflict_analyzer import slot_week_key
from misc.week_calendar import calendar_weeks_after
from models.interview import Interview

AI_NOTES_PREFIX = "大模型排班 - "


def match_time_slot_from_date(interview_date: datetime) -> str:
    weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    day_name = weekdays[interview_date.weekday()]
    hour = interview_date.hour
    ranges = [
        (19, 20, "19:00-20:00"),
        (20, 21, "20:00-21:00"),
        (21, 22, "21:00-22:00"),
        (10, 11, "10:00-11:00"),
        (11, 12, "11:00-12:00"),
        (14, 15, "14:00-15:00"),
        (15, 16, "15:00-16:00"),
        (16, 17, "16:00-17:00"),
    ]
    for start_h, end_h, label in ranges:
        if start_h <= hour < end_h:
            return f"{day_name} {label}"
    return f"{day_name} {hour:02d}:00-{(hour + 1):02d}:00"


def normalize_schedule_week(base_date: str, interview_date: datetime) -> int:
    week = calendar_weeks_after(base_date, interview_date)
    return 0 if week < 0 else 1 if week > 0 else 0


def resolve_interview_slot_key(interview: Interview, base_date: str) -> Optional[str]:
    if interview.time_slot is not None:
        return slot_week_key(
            interview.time_slot.slot_name,
            interview.time_slot.week_number or 0,
        )

    notes = interview.notes or ""
    if notes.startswith(AI_NOTES_PREFIX):
        payload = notes[len(AI_NOTES_PREFIX) :].split(" - ", 1)[0].strip()
        if "_week_" in payload:
            return payload

    if not interview.interview_date:
        return None

    slot_name = match_time_slot_from_date(interview.interview_date)
    week = normalize_schedule_week(base_date, interview.interview_date)
    return slot_week_key(slot_name, week)


def collect_existing_slot_counts(
    db: Session,
    base_date: str,
    *,
    stages: Sequence[str] = ("first_round", "second_round"),
) -> Dict[str, int]:
    rows = (
        db.query(Interview)
        .options(joinedload(Interview.time_slot))
        .filter(
            Interview.stage.in_(list(stages)),
            Interview.status == "scheduled",
        )
        .all()
    )
    counts: Dict[str, int] = defaultdict(int)
    for row in rows:
        key = resolve_interview_slot_key(row, base_date)
        if key:
            counts[key] += 1
    return dict(counts)
