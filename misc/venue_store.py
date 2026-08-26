"""面试场地名录持久化（JSON 文件，不改动数据库表结构）。"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

VENUES_PATH = Path("data/venues.json")
DEFAULT_VENUE_NAME = "紫金港 - 东A101"
LEGACY_VENUE_NAMES = ("紫金港A101", "紫金港 A101", "紫金港A 101")


def _ensure_dir() -> None:
    VENUES_PATH.parent.mkdir(parents=True, exist_ok=True)


def _now_iso() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _default_venues() -> List[Dict[str, Any]]:
    now = _now_iso()
    return [
        {
            "id": 1,
            "name": DEFAULT_VENUE_NAME,
            "description": "默认面试场地",
            "is_active": True,
            "created_at": now,
            "updated_at": now,
        }
    ]


def load_venues() -> List[Dict[str, Any]]:
    if not VENUES_PATH.exists():
        venues = _default_venues()
        save_venues(venues)
        return venues
    try:
        data = json.loads(VENUES_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            venues = _default_venues()
            save_venues(venues)
            return venues
        venues, renamed = _normalize_legacy_names(data)
        if not venues:
            venues = _default_venues()
            save_venues(venues)
            return venues
        if renamed:
            save_venues(venues)
        return venues
    except (json.JSONDecodeError, OSError):
        venues = _default_venues()
        save_venues(venues)
        return venues


def save_venues(venues: List[Dict[str, Any]]) -> None:
    _ensure_dir()
    VENUES_PATH.write_text(
        json.dumps(venues, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _normalize_legacy_names(venues: List[Dict[str, Any]]) -> tuple[List[Dict[str, Any]], bool]:
    changed = False
    for venue in venues:
        if venue.get("name") in LEGACY_VENUE_NAMES:
            venue["name"] = DEFAULT_VENUE_NAME
            venue["updated_at"] = _now_iso()
            changed = True
    return venues, changed


def list_venues() -> List[Dict[str, Any]]:
    venues = load_venues()
    return sorted(venues, key=lambda v: int(v.get("id") or 0))


def get_venue(venue_id: int) -> Optional[Dict[str, Any]]:
    for venue in load_venues():
        if int(venue.get("id") or 0) == venue_id:
            return venue
    return None


def _next_id(venues: List[Dict[str, Any]]) -> int:
    if not venues:
        return 1
    return max(int(v.get("id") or 0) for v in venues) + 1


def create_venue(name: str, description: str = "") -> Dict[str, Any]:
    venues = load_venues()
    name = name.strip()
    if any(v.get("name") == name for v in venues):
        raise ValueError("场地名称已存在")
    now = _now_iso()
    venue = {
        "id": _next_id(venues),
        "name": name,
        "description": (description or "").strip(),
        "is_active": True,
        "created_at": now,
        "updated_at": now,
    }
    venues.append(venue)
    save_venues(venues)
    return venue


def update_venue(
    venue_id: int,
    *,
    name: Optional[str] = None,
    description: Optional[str] = None,
    is_active: Optional[bool] = None,
) -> Dict[str, Any]:
    venues = load_venues()
    target = None
    for venue in venues:
        if int(venue.get("id") or 0) == venue_id:
            target = venue
            break
    if target is None:
        raise KeyError("场地不存在")

    if name is not None:
        name = name.strip()
        if not name:
            raise ValueError("场地名称不能为空")
        for venue in venues:
            if venue is not target and venue.get("name") == name:
                raise ValueError("场地名称已存在")
        target["name"] = name
    if description is not None:
        target["description"] = description.strip()
    if is_active is not None:
        target["is_active"] = bool(is_active)
    target["updated_at"] = _now_iso()
    save_venues(venues)
    return target


def delete_venue(venue_id: int) -> Dict[str, Any]:
    venues = load_venues()
    target = None
    remaining = []
    for venue in venues:
        if int(venue.get("id") or 0) == venue_id:
            target = venue
        else:
            remaining.append(venue)
    if target is None:
        raise KeyError("场地不存在")
    save_venues(remaining)
    return target
