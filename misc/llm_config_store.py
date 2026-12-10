"""管理员大模型配置持久化（不含敏感信息对外暴露完整 key）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

CONFIG_PATH = Path("data/llm_config.json")


def _ensure_dir() -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)


def mask_api_key(api_key: str) -> str:
    if not api_key:
        return ""
    if len(api_key) <= 8:
        return "*" * len(api_key)
    return f"{'*' * (len(api_key) - 4)}{api_key[-4:]}"


def load_llm_config() -> Dict[str, Any]:
    if not CONFIG_PATH.exists():
        return {}
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def save_llm_config(
    model_type: str,
    api_base_url: str,
    model_name: str,
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    _ensure_dir()
    current = load_llm_config()
    payload = {
        "model_type": model_type,
        "api_base_url": api_base_url,
        "model_name": model_name,
        "api_key": api_key if api_key else current.get("api_key", ""),
    }
    CONFIG_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return public_llm_config(payload)


def public_llm_config(raw: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    data = raw or load_llm_config()
    return {
        "model_type": data.get("model_type", "deepseek"),
        "api_base_url": data.get("api_base_url", ""),
        "model_name": data.get("model_name", ""),
        "api_key_masked": mask_api_key(data.get("api_key", "")),
        "has_api_key": bool(data.get("api_key")),
    }
