"""大模型驱动的面试排班服务。"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import requests

from misc.week_calendar import build_display_slot

MODEL_PRESETS: Dict[str, Dict[str, str]] = {
    "openai": {
        "label": "OpenAI",
        "api_base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o",
    },
    "deepseek": {
        "label": "DeepSeek",
        "api_base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
    },
    "qwen": {
        "label": "通义千问",
        "api_base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-plus",
    },
    "moonshot": {
        "label": "Moonshot (Kimi)",
        "api_base_url": "https://api.moonshot.cn/v1",
        "default_model": "moonshot-v1-8k",
    },
    "zhipu": {
        "label": "智谱 AI",
        "api_base_url": "https://open.bigmodel.cn/api/paas/v4",
        "default_model": "glm-4-flash",
    },
    "custom": {
        "label": "自定义 (OpenAI 兼容)",
        "api_base_url": "",
        "default_model": "",
    },
}


def normalize_time_slot(slot: str) -> str:
    """将 `周一_19` 转为 `周一 19:00-20:00`。"""
    slot = (slot or "").strip()
    if not slot:
        return slot
    if " " in slot:
        return slot
    if "_" in slot:
        day, hour = slot.split("_", 1)
        h = int(hour)
        return f"{day} {h:02d}:00-{h + 1:02d}:00"
    return slot


def format_time_slots(slots: List[str]) -> List[str]:
    return [normalize_time_slot(s) for s in slots if s]


def extract_json_object(text: str) -> Dict[str, Any]:
    text = (text or "").strip()
    if not text:
        raise ValueError("大模型返回内容为空")

    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError("无法从大模型响应中解析 JSON")
        return json.loads(text[start : end + 1])


def build_scheduling_prompt(
    candidates: List[Dict[str, Any]],
    base_date: str,
    max_candidates_per_slot: int,
    available_slots: List[str],
    available_venues: Optional[List[str]] = None,
    existing_slot_counts: Optional[Dict[str, int]] = None,
    per_slot_capacity: Optional[int] = None,
) -> str:
    venues = [v for v in (available_venues or []) if v] or ["场地A"]
    payload = {
        "base_date": base_date,
        "max_candidates_per_slot": max_candidates_per_slot,
        "per_slot_capacity": per_slot_capacity or max_candidates_per_slot,
        "available_time_slots": available_slots,
        "available_venues": venues,
        "existing_slot_usage": existing_slot_counts or {},
        "candidates": candidates,
        "rules": [
            "每位面试者只能安排在一个时间段",
            "必须优先安排在其 preferred_slots 中的时段",
            "week=0 表示 base_date 起该星期的第一次可选时段，week=1 表示再往后一周",
            "展示标签将按实际日历周自动显示为本周/下周/下下周",
            "existing_slot_usage 表示各时段已有排班人数，新方案不得使该时段总人数超过 per_slot_capacity",
            "同一 time_slot + week 组合的新增人数不得超过剩余容量",
            f"venue 必须从 available_venues 中选择: {', '.join(venues)}",
            "尽量在不同场地之间均衡分配人数",
            "无法安排的面试者放入 unscheduled_uids",
        ],
        "output_schema": {
            "schedules": [
                {
                    "uid": "学号",
                    "time_slot": "周一 19:00-20:00",
                    "week": 0,
                    "venue": "场地A",
                }
            ],
            "unscheduled_uids": ["学号"],
            "summary": "排班说明",
        },
    }
    return (
        "你是高校社团面试排班助手。请根据候选人可参加面试时间段，生成公平、可执行的排班方案。\n"
        "请只输出 JSON，不要输出 Markdown 说明。\n\n"
        f"{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )


def call_llm_chat_completion(
    api_base_url: str,
    api_key: str,
    model_name: str,
    prompt: str,
    timeout: int = 180,
) -> Tuple[str, Dict[str, int]]:
    base = api_base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        url = base
    else:
        url = f"{base}/chat/completions"

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "model": model_name,
        "messages": [
            {
                "role": "system",
                "content": "你是面试排班专家，擅长在满足候选人时间偏好的前提下做负载均衡排班。",
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
    }

    for use_json_mode in (True, False):
        request_body = dict(body)
        if use_json_mode:
            request_body["response_format"] = {"type": "json_object"}

        try:
            response = requests.post(url, headers=headers, json=request_body, timeout=timeout)
        except requests.RequestException as exc:
            raise ValueError(f"调用大模型 API 失败: {exc}") from exc

        if response.status_code >= 400:
            if use_json_mode:
                continue
            detail = response.text[:500]
            raise ValueError(f"大模型 API 返回错误 ({response.status_code}): {detail}")

        data = response.json()
        usage_raw = data.get("usage") or {}
        usage = {
            "prompt_tokens": int(usage_raw.get("prompt_tokens") or 0),
            "completion_tokens": int(usage_raw.get("completion_tokens") or 0),
            "total_tokens": int(usage_raw.get("total_tokens") or 0),
        }
        try:
            return data["choices"][0]["message"]["content"], usage
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError(f"大模型响应格式异常: {data}") from exc

    detail = response.text[:500] if "response" in locals() else "unknown error"
    raise ValueError(f"大模型 API 返回错误: {detail}")


def validate_and_build_schedule_results(
    llm_result: Dict[str, Any],
    candidates_by_uid: Dict[str, Any],
    base_date: str,
    max_candidates_per_slot: int,
    calculate_slot_date_fn,
    allowed_venues: Optional[List[str]] = None,
    existing_slot_counts: Optional[Dict[str, int]] = None,
    per_slot_capacity: Optional[int] = None,
) -> Tuple[List[Dict[str, Any]], List[Any], Dict[str, int], Dict[str, List[str]]]:
    venues = [v for v in (allowed_venues or []) if v] or ["场地A"]
    schedules = llm_result.get("schedules") or []
    unscheduled_uids = set(llm_result.get("unscheduled_uids") or [])
    capacity = per_slot_capacity or max_candidates_per_slot

    schedule_results: List[Dict[str, Any]] = []
    slot_counts: Dict[str, int] = defaultdict(int, existing_slot_counts or {})
    slot_members: Dict[str, List[str]] = defaultdict(list)
    assigned_uids = set()

    for item in schedules:
        uid = str(item.get("uid", "")).strip()
        if not uid or uid not in candidates_by_uid:
            continue

        candidate = candidates_by_uid[uid]
        time_slot = normalize_time_slot(str(item.get("time_slot", "")).strip())
        if not time_slot:
            unscheduled_uids.add(uid)
            continue

        try:
            week = int(item.get("week", 0))
        except (TypeError, ValueError):
            week = 0
        week = 0 if week < 0 else 1 if week > 0 else 0

        preferences = format_time_slots(
            json.loads(candidate.interview_time_slots)
            if isinstance(candidate.interview_time_slots, str)
            else (candidate.interview_time_slots or [])
        )
        if time_slot not in preferences:
            unscheduled_uids.add(uid)
            continue

        slot_key = f"{time_slot}_week_{week}"
        if slot_counts[slot_key] >= capacity:
            unscheduled_uids.add(uid)
            continue

        if uid in assigned_uids:
            continue

        slot_counts[slot_key] += 1
        assigned_uids.add(uid)
        slot_members[slot_key].append(uid)

        interview_date = calculate_slot_date_fn(base_date, time_slot, week)
        display_slot = build_display_slot(base_date, time_slot, interview_date)
        venue = (item.get("venue") or venues[0]).strip() or venues[0]
        if venue not in venues:
            venue = venues[slot_counts[slot_key] % len(venues)]

        schedule_results.append(
            {
                "uid": uid,
                "name": candidate.name,
                "time_slot": slot_key,
                "display_slot": display_slot,
                "interview_date": interview_date,
                "venue": venue,
                "candidate_index": slot_counts[slot_key],
                "total_in_slot": 0,
                "week": week,
            }
        )

    for result in schedule_results:
        result["total_in_slot"] = slot_counts[result["time_slot"]]

    unscheduled_candidates = [
        candidates_by_uid[uid]
        for uid in unscheduled_uids
        if uid in candidates_by_uid and uid not in assigned_uids
    ]

    venue_assignments: Dict[str, List[str]] = defaultdict(list)
    for result in schedule_results:
        venue_assignments[result["time_slot"]].append(result["venue"])
    venue_assignments = {key: sorted(set(values)) for key, values in venue_assignments.items()}
    return schedule_results, unscheduled_candidates, dict(slot_counts), venue_assignments


def generate_schedule_via_llm(
    candidates: List[Any],
    base_date: str,
    max_candidates_per_slot: int,
    model_type: str,
    api_base_url: str,
    api_key: str,
    model_name: str,
    calculate_slot_date_fn,
    available_slots: Optional[List[str]] = None,
    available_venues: Optional[List[str]] = None,
    existing_slot_counts: Optional[Dict[str, int]] = None,
    per_slot_capacity: Optional[int] = None,
) -> Dict[str, Any]:
    datetime.strptime(base_date, "%Y-%m-%d")

    preset = MODEL_PRESETS.get(model_type, MODEL_PRESETS["custom"])
    resolved_base_url = (api_base_url or preset.get("api_base_url") or "").strip()
    resolved_model = (model_name or preset.get("default_model") or "").strip()

    if not resolved_base_url:
        raise ValueError("请填写 API Base URL")
    if not resolved_model:
        raise ValueError("请填写模型名称")
    if not api_key:
        raise ValueError("请填写 API Key")

    candidates_by_uid = {c.uid: c for c in candidates}
    candidate_payload = []
    slot_set = set(available_slots or [])

    for candidate in candidates:
        raw_slots = (
            json.loads(candidate.interview_time_slots)
            if isinstance(candidate.interview_time_slots, str)
            else (candidate.interview_time_slots or [])
        )
        formatted_slots = format_time_slots(raw_slots)
        slot_set.update(formatted_slots)
        candidate_payload.append(
            {
                "uid": candidate.uid,
                "name": candidate.name,
                "major_name": candidate.major_name,
                "grade": candidate.grade,
                "interview_status": candidate.interview_status,
                "preferred_slots": formatted_slots,
            }
        )

    venues = [v for v in (available_venues or []) if v]

    prompt = build_scheduling_prompt(
        candidates=candidate_payload,
        base_date=base_date,
        max_candidates_per_slot=max_candidates_per_slot,
        available_slots=sorted(slot_set),
        available_venues=venues,
        existing_slot_counts=existing_slot_counts,
        per_slot_capacity=per_slot_capacity,
    )

    llm_text, token_usage = call_llm_chat_completion(
        api_base_url=resolved_base_url,
        api_key=api_key,
        model_name=resolved_model,
        prompt=prompt,
    )
    llm_result = extract_json_object(llm_text)

    schedule_results, unscheduled, time_slot_counts, venue_assignments = (
        validate_and_build_schedule_results(
            llm_result=llm_result,
            candidates_by_uid=candidates_by_uid,
            base_date=base_date,
            max_candidates_per_slot=max_candidates_per_slot,
            calculate_slot_date_fn=calculate_slot_date_fn,
            allowed_venues=venues,
            existing_slot_counts=existing_slot_counts,
            per_slot_capacity=per_slot_capacity,
        )
    )

    return {
        "schedule_results": schedule_results,
        "unscheduled": unscheduled,
        "time_slot_counts": time_slot_counts,
        "venue_assignments": venue_assignments,
        "llm_summary": llm_result.get("summary", ""),
        "model_used": resolved_model,
        "token_usage": token_usage,
    }
