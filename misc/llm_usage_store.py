"""AI 排班 Token 使用记录持久化。"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

USAGE_LOG_PATH = Path("data/llm_usage_log.json")
MAX_ENTRIES = 200


def _ensure_dir() -> None:
    USAGE_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)


def load_usage_log() -> List[Dict[str, Any]]:
    if not USAGE_LOG_PATH.exists():
        return []
    try:
        data = json.loads(USAGE_LOG_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def append_usage_record(
    *,
    model_name: str,
    prompt_tokens: int,
    completion_tokens: int,
    total_tokens: int,
    candidate_count: int = 0,
    scheduled_count: int = 0,
) -> Dict[str, Any]:
    _ensure_dir()
    records = load_usage_log()
    entry = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "model_name": model_name,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "candidate_count": candidate_count,
        "scheduled_count": scheduled_count,
    }
    records.append(entry)
    if len(records) > MAX_ENTRIES:
        records = records[-MAX_ENTRIES:]
    USAGE_LOG_PATH.write_text(
        json.dumps(records, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return entry


def get_usage_history(limit: int = 50) -> List[Dict[str, Any]]:
    records = load_usage_log()
    if limit <= 0:
        return records
    return records[-limit:]
