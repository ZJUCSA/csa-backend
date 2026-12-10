"""面试形式可行性分析：检测一对一/一对多下是否存在不可避免的时间冲突。"""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from misc.llm_scheduler import format_time_slots
from misc.week_calendar import build_display_slot


SlotWeek = Tuple[str, int]


def slot_week_key(slot: str, week: int) -> str:
    return f"{slot}_week_{week}"


def parse_slot_week_key(slot_key: str) -> Optional[SlotWeek]:
    if "_week_" not in slot_key:
        return None
    slot, week_raw = slot_key.rsplit("_week_", 1)
    try:
        week = int(week_raw)
    except ValueError:
        return None
    week = 0 if week < 0 else 1 if week > 0 else 0
    return slot, week


def get_effective_slot_capacity(
    interview_format: str,
    max_candidates_per_slot: int,
    venue_count: int,
) -> int:
    """单个 (时间段, 周次) 在指定面试形式下的最大可容纳人数。"""
    venues = max(1, venue_count)
    max_per = max(1, max_candidates_per_slot)
    if interview_format == "one_to_one":
        return venues
    if interview_format == "one_to_many":
        return max_per
    if interview_format == "many_to_many":
        return max_per * venues
    return max_per


def _max_flow_assign_candidates(
    candidate_options: Dict[str, List[SlotWeek]],
    slot_capacities: Dict[SlotWeek, int],
) -> Dict[str, SlotWeek]:
    """最大流求解：为候选人在剩余时段容量内分配具体时段。"""
    if not candidate_options:
        return {}

    active_capacities = {key: cap for key, cap in slot_capacities.items() if cap > 0}
    if not active_capacities:
        return {}

    slot_week_keys = sorted(active_capacities.keys())
    slot_index = {key: idx for idx, key in enumerate(slot_week_keys)}
    uids = sorted(candidate_options.keys())

    source = 0
    candidate_base = 1
    slot_base = candidate_base + len(uids)
    sink = slot_base + len(slot_week_keys)
    node_count = sink + 1

    graph: List[List[List[int]]] = [[] for _ in range(node_count)]

    def add_edge(frm: int, to: int, cap: int) -> None:
        graph[frm].append([to, len(graph[to]), cap])
        graph[to].append([frm, len(graph[frm]) - 1, 0])

    for idx, uid in enumerate(uids):
        candidate_node = candidate_base + idx
        add_edge(source, candidate_node, 1)
        seen_slots = set()
        for slot_key in candidate_options[uid]:
            if slot_key in seen_slots or slot_key not in slot_index:
                continue
            seen_slots.add(slot_key)
            slot_node = slot_base + slot_index[slot_key]
            add_edge(candidate_node, slot_node, 1)

    for slot_idx, slot_key in enumerate(slot_week_keys):
        add_edge(slot_base + slot_idx, sink, active_capacities[slot_key])

    assignments: Dict[str, SlotWeek] = {}
    while True:
        parent = [-1] * node_count
        parent_edge: List[Optional[List[int]]] = [None] * node_count
        parent[source] = source
        queue = [source]
        head = 0
        while head < len(queue) and parent[sink] == -1:
            node = queue[head]
            head += 1
            for edge in graph[node]:
                to_node, _, capacity = edge
                if parent[to_node] == -1 and capacity > 0:
                    parent[to_node] = node
                    parent_edge[to_node] = edge
                    queue.append(to_node)

        if parent[sink] == -1:
            break

        matched_uid: Optional[str] = None
        matched_slot: Optional[SlotWeek] = None
        node = sink
        while node != source:
            prev = parent[node]
            edge = parent_edge[node]
            assert edge is not None
            if candidate_base <= prev < slot_base and slot_base <= node < sink:
                matched_uid = uids[prev - candidate_base]
                matched_slot = slot_week_keys[node - slot_base]
            edge[2] -= 1
            rev_idx = edge[1]
            graph[node][rev_idx][2] += 1
            node = prev

        if matched_uid and matched_slot:
            assignments[matched_uid] = matched_slot

    return assignments


def _max_flow_assignable_count(
    candidate_options: Dict[str, List[SlotWeek]],
    slot_capacity: int,
    existing_slot_counts: Optional[Dict[str, int]] = None,
) -> int:
    """用最大流计算在当前容量下最多能排多少人。"""
    if not candidate_options:
        return 0

    slot_week_keys = sorted({key for opts in candidate_options.values() for key in opts})
    if not slot_week_keys:
        return 0

    slot_capacities: Dict[SlotWeek, int] = {}
    for slot, week in slot_week_keys:
        key = slot_week_key(slot, week)
        used = (existing_slot_counts or {}).get(key, 0)
        slot_capacities[(slot, week)] = max(0, slot_capacity - used)
    return len(_max_flow_assign_candidates(candidate_options, slot_capacities))


def _parse_candidate_preferred_slots(candidate: Any) -> List[str]:
    raw = candidate.interview_time_slots
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            parsed = []
    else:
        parsed = raw or []
    if not isinstance(parsed, list):
        return []
    return format_time_slots([str(item) for item in parsed if item])


def _build_candidate_slot_options(preferred_slots: Sequence[str]) -> List[SlotWeek]:
    options: List[SlotWeek] = []
    for slot in preferred_slots:
        options.append((slot, 0))
        options.append((slot, 1))
    return options


def _collect_conflict_slots(
    candidate_options: Dict[str, List[SlotWeek]],
    candidates_by_uid: Dict[str, Any],
    slot_capacity: int,
) -> List[Dict[str, Any]]:
    """找出需求明显超过单时段容量的热点冲突。"""
    slot_demand: Dict[str, List[str]] = defaultdict(list)
    for uid, options in candidate_options.items():
        seen_slots = set()
        for slot, _week in options:
            if slot in seen_slots:
                continue
            seen_slots.add(slot)
            slot_demand[slot].append(uid)

    conflicts: List[Dict[str, Any]] = []
    for slot, uids in sorted(slot_demand.items(), key=lambda item: len(item[1]), reverse=True):
        demand = len(uids)
        if demand <= slot_capacity:
            continue
        names = [getattr(candidates_by_uid[uid], "name", uid) for uid in uids[:8]]
        conflicts.append(
            {
                "time_slot": slot,
                "demand": demand,
                "capacity": slot_capacity,
                "candidate_uids": uids[:20],
                "candidate_names": names,
            }
        )
    return conflicts[:8]


def analyze_interview_format_feasibility(
    candidates: Sequence[Any],
    interview_format: str,
    max_candidates_per_slot: int,
    venue_count: int,
    existing_slot_counts: Optional[Dict[str, int]] = None,
) -> Dict[str, Any]:
    """分析当前面试形式能否为全部待排班同学生成可行方案。"""
    if interview_format == "many_to_many":
        return {
            "feasible": True,
            "assignable_count": len(candidates),
            "total_candidates": len(candidates),
            "suggest_many_to_many": False,
            "many_to_many_feasible": True,
            "conflict_slots": [],
            "message": "",
            "format_recommendation": None,
        }

    candidates_by_uid = {c.uid: c for c in candidates}
    candidate_options: Dict[str, List[SlotWeek]] = {}
    for candidate in candidates:
        preferred = _parse_candidate_preferred_slots(candidate)
        if not preferred:
            continue
        candidate_options[candidate.uid] = _build_candidate_slot_options(preferred)

    total = len(candidates)
    if total == 0:
        return {
            "feasible": True,
            "assignable_count": 0,
            "total_candidates": 0,
            "suggest_many_to_many": False,
            "many_to_many_feasible": True,
            "conflict_slots": [],
            "message": "",
            "format_recommendation": None,
        }

    slot_capacity = get_effective_slot_capacity(
        interview_format, max_candidates_per_slot, venue_count
    )
    assignable = _max_flow_assignable_count(
        candidate_options, slot_capacity, existing_slot_counts
    )
    feasible = assignable >= total
    conflict_slots = _collect_conflict_slots(
        candidate_options, candidates_by_uid, slot_capacity
    )

    many_capacity = get_effective_slot_capacity(
        "many_to_many", max_candidates_per_slot, venue_count
    )
    many_assignable = _max_flow_assignable_count(
        candidate_options, many_capacity, existing_slot_counts
    )
    many_to_many_feasible = many_assignable >= total

    format_label = {
        "one_to_one": "一对一",
        "one_to_many": "一对多",
    }.get(interview_format, interview_format)

    suggest_many_to_many = (not feasible) and many_to_many_feasible
    message = ""
    format_recommendation: Optional[str] = None

    if suggest_many_to_many:
        format_recommendation = "many_to_many"
        sample = conflict_slots[0] if conflict_slots else None
        if sample:
            names = "、".join(sample["candidate_names"][:3])
            message = (
                f"当前选择「{format_label}」时，至少 {total - assignable} 人无法避免时间冲突"
                f"（如 {sample['time_slot']} 有 {sample['demand']} 人可选，"
                f"但该形式每时段最多 {sample['capacity']} 人）。"
                f"涉及同学包括 {names} 等。建议改用「多对多」面试形式。"
            )
        else:
            message = (
                f"当前选择「{format_label}」无法为全部 {total} 人安排面试，"
                f"但改用「多对多」后可排下 {many_assignable} 人。建议切换为多对多。"
            )
    elif not feasible:
        message = (
            f"当前参数下最多只能排 {assignable}/{total} 人。"
            f"请增加勾选场地、提高每时段最大人数，或让同学补充更多可面试时间段。"
        )

    existing_total = sum((existing_slot_counts or {}).values())
    if existing_total > 0 and not message:
        message = f"已有 {existing_total} 人排班，时段剩余容量已计入本次分析。"

    return {
        "feasible": feasible,
        "assignable_count": assignable,
        "total_candidates": total,
        "suggest_many_to_many": suggest_many_to_many,
        "many_to_many_feasible": many_to_many_feasible,
        "many_to_many_assignable_count": many_assignable,
        "conflict_slots": conflict_slots,
        "message": message,
        "format_recommendation": format_recommendation,
        "slot_capacity": slot_capacity,
        "interview_format": interview_format,
        "existing_scheduled_count": existing_total,
        "existing_slot_counts": existing_slot_counts or {},
    }


def fill_unscheduled_candidates(
    candidates: Sequence[Any],
    schedule_results: List[Dict[str, Any]],
    *,
    interview_format: str,
    max_candidates_per_slot: int,
    venue_count: int,
    venues: List[str],
    base_date: str,
    calculate_slot_date_fn,
    existing_slot_counts: Optional[Dict[str, int]] = None,
) -> Tuple[List[Dict[str, Any]], List[Any]]:
    """在大模型排班后，用确定性算法为剩余同学补排时段。"""
    resolved_venues = [v for v in venues if v] or ["场地A"]
    per_slot_capacity = get_effective_slot_capacity(
        interview_format, max_candidates_per_slot, venue_count
    )
    candidates_by_uid = {candidate.uid: candidate for candidate in candidates}
    assigned_uids = {item["uid"] for item in schedule_results}

    slot_counts: Dict[str, int] = defaultdict(int, existing_slot_counts or {})
    for item in schedule_results:
        slot_counts[item["time_slot"]] += 1

    candidate_options: Dict[str, List[SlotWeek]] = {}
    all_slot_week_keys: set[SlotWeek] = set()
    for candidate in candidates:
        if candidate.uid in assigned_uids:
            continue
        preferred = _parse_candidate_preferred_slots(candidate)
        if not preferred:
            continue
        options = _build_candidate_slot_options(preferred)
        candidate_options[candidate.uid] = options
        all_slot_week_keys.update(options)

    if not candidate_options:
        unscheduled = [c for c in candidates if c.uid not in assigned_uids]
        return [], unscheduled

    slot_capacities: Dict[SlotWeek, int] = {}
    for slot, week in all_slot_week_keys:
        slot_key = slot_week_key(slot, week)
        used = slot_counts.get(slot_key, 0)
        slot_capacities[(slot, week)] = max(0, per_slot_capacity - used)

    assignments = _max_flow_assign_candidates(candidate_options, slot_capacities)
    fallback_results: List[Dict[str, Any]] = []

    for uid, (slot, week) in assignments.items():
        candidate = candidates_by_uid[uid]
        slot_key = slot_week_key(slot, week)
        slot_counts[slot_key] += 1
        interview_date = calculate_slot_date_fn(base_date, slot, week)
        display_slot = build_display_slot(base_date, slot, interview_date)
        venue = resolved_venues[(slot_counts[slot_key] - 1) % len(resolved_venues)]
        fallback_results.append(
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
                "assigned_by": "fallback",
            }
        )

    for result in fallback_results:
        result["total_in_slot"] = slot_counts[result["time_slot"]]

    for result in schedule_results:
        result["total_in_slot"] = slot_counts[result["time_slot"]]

    still_unassigned = [
        candidates_by_uid[uid]
        for uid in candidate_options
        if uid not in assignments
    ]
    no_preference = [
        candidate
        for candidate in candidates
        if candidate.uid not in assigned_uids and candidate.uid not in candidate_options
    ]
    return fallback_results, still_unassigned + no_preference


def build_unscheduled_details(unscheduled: Sequence[Any]) -> List[Dict[str, str]]:
    return [
        {
            "uid": candidate.uid,
            "name": candidate.name,
        }
        for candidate in unscheduled
    ]
