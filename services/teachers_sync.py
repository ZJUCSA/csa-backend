"""
职责范围：从标准浙大个人主页抽取教师公开字段，并生成后台待审核同步草稿。
功能边界：本模块不解析非标准个人主页、不直接写缓存文件，也不决定同步草稿是否发布。
"""

import re
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser

import requests

from services.teachers_cache import (
    TeacherAdminRecord,
    TeacherDraft,
    TeacherDraftChange,
    TeacherMeta,
    TeacherStore,
    is_standard_homepage_url,
    normalize_teacher_store,
)


REQUEST_TIMEOUT_SECONDS = 15
USER_AGENT = "ZJUCSA website teacher roster sync/2.0"
SYNC_FIELDS = [
    ("name", "姓名"),
    ("title", "职称"),
    ("affiliation", "单位"),
    ("email", "邮箱"),
    ("research_areas", "研究方向"),
    ("summary", "简介摘要"),
    ("bio", "详细简介"),
]


class TeacherSyncError(Exception):
    """Raised when the teacher sync workflow cannot be completed."""

    def __init__(self, message: str, attempts: list["FetchAttempt"] | None = None) -> None:
        super().__init__(message)
        self.attempts = attempts or []


@dataclass
class FetchAttempt:
    url: str
    status: str
    mechanism: str
    evidence: str = ""
    blocker_category: str = ""


@dataclass
class TeacherSyncResult:
    data: TeacherStore
    attempts: list[FetchAttempt]


def fetch_source_html(url: str, session: requests.Session | None = None) -> tuple[str, FetchAttempt]:
    client = session or requests.Session()

    try:
        response = client.get(
            url,
            timeout=REQUEST_TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT},
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        return "", FetchAttempt(
            url=url,
            status="blocked",
            mechanism="requests.get",
            evidence=str(exc),
            blocker_category="network",
        )

    response.encoding = response.apparent_encoding or response.encoding
    return response.text, FetchAttempt(
        url=url,
        status="success",
        mechanism="requests.get",
        evidence=f"HTTP {response.status_code}, {len(response.text)} bytes",
    )


def sync_teacher_store(
    store: TeacherStore,
    target_ids: set[str] | None = None,
    session: requests.Session | None = None,
) -> TeacherSyncResult:
    attempts: list[FetchAttempt] = []
    synced_items: list[TeacherAdminRecord] = []
    selected_ids = target_ids or {record.id for record in store.items}

    for record in normalize_teacher_store(store).items:
        if record.id not in selected_ids:
            synced_items.append(record)
            continue

        synced_record, record_attempts = sync_teacher_record(record, session=session)
        attempts.extend(record_attempts)
        synced_items.append(synced_record)

    synced_store = normalize_teacher_store(TeacherStore(items=synced_items, meta=_build_sync_meta(synced_items)))
    return TeacherSyncResult(data=synced_store, attempts=attempts)


def sync_teacher_record(
    record: TeacherAdminRecord,
    session: requests.Session | None = None,
) -> tuple[TeacherAdminRecord, list[FetchAttempt]]:
    synced_record = record.copy(deep=True)
    source_url = synced_record.source_config.standard_homepage_url.strip()

    if not source_url:
        synced_record.draft = TeacherDraft(
            status="no_source",
            fetched_at=now_iso(),
            message="未配置标准浙大个人主页，需人工维护公开资料。",
        )
        return synced_record, []

    if not is_standard_homepage_url(source_url):
        synced_record.draft = TeacherDraft(
            status="unsupported",
            fetched_at=now_iso(),
            source_url=source_url,
            message="该主页不是标准浙大个人主页，仅作为外部链接展示，字段需人工维护。",
        )
        return synced_record, []

    html, attempt = fetch_source_html(source_url, session=session)
    if attempt.status != "success":
        synced_record.draft = TeacherDraft(
            status="failed",
            fetched_at=now_iso(),
            source_url=source_url,
            message=f"无法访问标准主页，已保留已发布资料：{_shorten(attempt.evidence)}",
        )
        return synced_record, [attempt]

    extracted = parse_standard_zju_profile(html, expected_name=synced_record.published.name)
    if not extracted:
        synced_record.draft = TeacherDraft(
            status="failed",
            fetched_at=now_iso(),
            source_url=source_url,
            message="标准主页已访问，但未识别到可同步字段，需人工核对页面内容。",
            extracted={},
            changes=[],
        )
        return synced_record, [attempt]

    changes = build_draft_changes(synced_record, extracted)
    synced_record.draft = TeacherDraft(
        status="pending" if changes else "no_change",
        fetched_at=now_iso(),
        source_url=source_url,
        message="发现待审核变更。" if changes else "标准主页已读取，公开资料暂无变化。",
        extracted=extracted,
        changes=changes,
    )
    return synced_record, [attempt]


def parse_standard_zju_profile(html: str, expected_name: str = "") -> dict[str, object]:
    lines = extract_text_lines(html)
    name = _first_value(_value_after_label(lines, "姓名"), expected_name)
    name_index = _find_exact_line(lines, expected_name) if expected_name else None

    if name_index is None and name:
        name_index = _find_exact_line(lines, name)

    title = _first_value(
        _value_after_label(lines, "职称"),
        _value_after_label(lines, "职务"),
        _collect_title_after_name(lines, name_index),
    )
    affiliation = _first_value(_value_after_label(lines, "单位"), _value_after_label(lines, "院系"))
    email = _value_after_label(lines, "邮箱")
    research_text = _first_value(
        _value_after_label(lines, "研究方向"),
        _value_after_label(lines, "主要研究方向"),
    )
    research_areas = split_research_areas(research_text)

    extracted: dict[str, object] = {}
    if name:
        extracted["name"] = name
    if title:
        extracted["title"] = title
    if affiliation:
        extracted["affiliation"] = affiliation
    if email:
        extracted["email"] = email
    if research_areas:
        extracted["research_areas"] = research_areas

    if name and research_areas:
        summary, bio = build_objective_text(name, title, research_areas)
        extracted["summary"] = summary
        extracted["bio"] = bio

    return extracted


def build_draft_changes(record: TeacherAdminRecord, extracted: dict[str, object]) -> list[TeacherDraftChange]:
    changes = []

    for field, label in SYNC_FIELDS:
        if field not in extracted:
            continue

        current = getattr(record.published, field)
        proposed = extracted[field]
        if _normalize_value(current) == _normalize_value(proposed):
            continue

        changes.append(
            TeacherDraftChange(
                field=field,
                label=label,
                current=current,
                proposed=proposed,
            )
        )

    return changes


def apply_draft_changes(record: TeacherAdminRecord, fields: list[str] | None = None) -> TeacherAdminRecord:
    updated = record.copy(deep=True)
    if updated.draft.status != "pending":
        return updated

    allowed_fields = set(fields or [change.field for change in updated.draft.changes])
    accepted_fields = []

    for change in updated.draft.changes:
        if change.field not in allowed_fields:
            continue

        setattr(updated.published, change.field, change.proposed)
        updated.field_sources[change.field] = "synced"
        accepted_fields.append(change.field)

    if accepted_fields:
        updated.published.source_url = updated.draft.source_url or updated.published.source_url
        updated.published.source_status = "published"
        updated.published.last_synced_at = updated.draft.fetched_at
        updated.published.sync_note = "同步建议已审核发布。"
        updated.updated_at = updated.draft.fetched_at

    remaining_changes = [change for change in updated.draft.changes if change.field not in accepted_fields]
    updated.draft = TeacherDraft(
        status="pending" if remaining_changes else "applied",
        fetched_at=updated.draft.fetched_at,
        source_url=updated.draft.source_url,
        message="仍有未处理的同步建议。" if remaining_changes else "同步建议已发布。",
        extracted=updated.draft.extracted,
        changes=remaining_changes,
    )
    return updated


def refresh_draft_against_published(record: TeacherAdminRecord) -> TeacherAdminRecord:
    updated = record.copy(deep=True)
    if updated.draft.status != "pending":
        return updated

    refreshed_changes = []
    for change in updated.draft.changes:
        if not hasattr(updated.published, change.field):
            continue

        current = getattr(updated.published, change.field)
        if _normalize_value(current) == _normalize_value(change.proposed):
            continue

        refreshed_changes.append(
            TeacherDraftChange(
                field=change.field,
                label=change.label,
                current=current,
                proposed=change.proposed,
            )
        )

    updated.draft = TeacherDraft(
        status="pending" if refreshed_changes else "no_change",
        fetched_at=updated.draft.fetched_at,
        source_url=updated.draft.source_url,
        message="仍有未处理的同步建议。" if refreshed_changes else "公开资料已与同步建议一致。",
        extracted=updated.draft.extracted,
        changes=refreshed_changes,
    )
    return updated


def discard_draft(record: TeacherAdminRecord) -> TeacherAdminRecord:
    updated = record.copy(deep=True)
    updated.draft = TeacherDraft(
        status="ignored",
        fetched_at=updated.draft.fetched_at,
        source_url=updated.draft.source_url,
        message="同步建议已忽略，公开资料保持不变。",
    )
    return updated


def split_research_areas(value: str) -> list[str]:
    normalized = re.sub(r"\s+", " ", value.replace("：", ":")).strip(" :，,、。")
    if not normalized:
        return []

    parts = re.split(r"[、，,;；]+|和", normalized)
    return _unique([part.strip(" .。") for part in parts if part.strip(" .。")])


def build_objective_text(name: str, title: str, research_areas: list[str]) -> tuple[str, str]:
    areas = "、".join(research_areas)
    identity = f"{name}，{title}" if title else name
    if not areas:
        return f"{identity}。", f"{name}的公开资料暂未列出明确研究方向。"

    summary = f"{identity}，主要研究方向包括{areas}。"
    bio = f"{name}的个人主页列出的研究方向为{areas}。"
    return summary, bio


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def extract_text_lines(html: str) -> list[str]:
    parser = _TextExtractor()
    parser.feed(html)
    return parser.lines


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style", "noscript"}:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript"} and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return

        text = re.sub(r"\s+", " ", data).strip()
        if text:
            self.lines.append(text)


def _build_sync_meta(items: list[TeacherAdminRecord]) -> TeacherMeta:
    pending_count = sum(1 for item in items if item.draft.status == "pending")
    no_change_count = sum(1 for item in items if item.draft.status == "no_change")
    manual_count = sum(1 for item in items if item.draft.status in {"no_source", "unsupported", "failed"})
    status = "pending_review" if pending_count else "synced"
    note = (
        f"同步完成：{pending_count} 位教师有待审核变更，"
        f"{no_change_count} 位无变化，{manual_count} 位需人工维护或核对。"
    )
    return TeacherMeta(
        last_synced_at=now_iso(),
        source_status=status,
        source_url="standard_homepage_url",
        sync_note=note,
    )


def _find_exact_line(lines: list[str], value: str) -> int | None:
    if not value:
        return None

    try:
        return lines.index(value)
    except ValueError:
        return None


def _collect_title_after_name(lines: list[str], name_index: int | None) -> str:
    if name_index is None:
        return ""

    values = []
    stop_labels = {"单位", "院系", "邮箱", "研究方向", "主要研究方向", "个人简介"}
    for line in lines[name_index + 1:]:
        if line in stop_labels or any(line.startswith(label) for label in stop_labels):
            break
        if line in {"博士", "|", "，", ","}:
            continue
        values.append(line.strip(" ，,|/"))
        if len(values) >= 5:
            break

    return normalize_title(values)


def _value_after_label(lines: list[str], label: str) -> str:
    for index, line in enumerate(lines):
        if line == label:
            return lines[index + 1] if index + 1 < len(lines) else ""
        if line.startswith(label):
            value = re.sub(rf"^{re.escape(label)}\s*[:：]?", "", line).strip()
            if value:
                return value

    return ""


def normalize_title(parts: list[str]) -> str:
    cleaned = [part.strip(" ，,") for part in parts if part.strip(" ，,|/")]
    return re.sub(r"\s+", " ", " | ".join(cleaned)).strip(" |")


def _first_value(*values: str) -> str:
    return next((value for value in values if value), "")


def _normalize_value(value: object) -> object:
    if isinstance(value, list):
        return [str(item).strip() for item in value]
    if isinstance(value, str):
        return re.sub(r"\s+", " ", value).strip()
    return value


def _shorten(value: str, limit: int = 160) -> str:
    normalized = re.sub(r"\s+", " ", value).strip()
    if len(normalized) <= limit:
        return normalized

    return normalized[: limit - 3] + "..."


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)

    return result
