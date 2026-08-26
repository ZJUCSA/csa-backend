"""排班元信息辅助（不依赖数据库额外字段）。"""

from __future__ import annotations

from typing import Optional

AI_SCHEDULE_NOTES_PREFIX = "大模型排班"


def schedule_is_pinned(notes: Optional[str]) -> bool:
    """手动排班视为固定；AI 排班 notes 以「大模型排班」开头。"""
    if not notes:
        return True
    return not str(notes).startswith(AI_SCHEDULE_NOTES_PREFIX)
