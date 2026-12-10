"""
职责范围：提供教师介绍公开读取接口，以及后台教师资料维护、同步草稿和审核发布接口。
功能边界：本路由只处理 HTTP 入参、响应和权限，不直接实现远程解析规则或前端展示逻辑。
"""

import re
from urllib.parse import urlparse
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from misc.auth import login_required_publisher
from services.teachers_cache import (
    HomepageUrl,
    PublicTeacherDetailResponse,
    PublicTeacherListResponse,
    TeacherAdminRecord,
    TeacherAdminResponse,
    TeacherCacheError,
    TeacherDraft,
    TeacherItem,
    TeacherMeta,
    TeacherSourceConfig,
    TeacherStore,
    is_standard_homepage_url,
    load_teacher_store,
    public_response_from_store,
    write_teacher_store,
)
from services.teachers_sync import (
    apply_draft_changes,
    discard_draft,
    now_iso,
    refresh_draft_against_published,
    sync_teacher_store,
)


router = APIRouter()


class TeacherAdminSaveRequest(BaseModel):
    id: str = ""
    enabled: bool = True
    sort_order: int | None = None
    published: dict = Field(default_factory=dict)
    source_config: TeacherSourceConfig = Field(default_factory=TeacherSourceConfig)
    field_sources: dict[str, str] = Field(default_factory=dict)


class TeacherAdminSyncRequest(BaseModel):
    id: str = ""


class TeacherAdminPublishRequest(BaseModel):
    id: str
    fields: list[str] | None = None


class TeacherAdminDeleteResponse(BaseModel):
    ok: bool = True
    meta: TeacherMeta


AUTO_ID_PLACEHOLDERS = {"", "teacher-temp"}
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def load_store_or_503() -> TeacherStore:
    try:
        return load_teacher_store()
    except TeacherCacheError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


def write_store_or_503(store: TeacherStore) -> None:
    try:
        write_teacher_store(store)
    except TeacherCacheError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@router.get("/list", response_model=PublicTeacherListResponse)
def get_teacher_list():
    return public_response_from_store(load_store_or_503())


@router.get("/detail", response_model=PublicTeacherDetailResponse)
def get_teacher_detail(id: str):
    data = public_response_from_store(load_store_or_503())
    teacher = next((item for item in data.items if item.id == id), None)

    if teacher is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Teacher not found",
        )

    return PublicTeacherDetailResponse(item=teacher, meta=data.meta)


@router.get(
    "/admin/list",
    response_model=TeacherAdminResponse,
    dependencies=[Depends(login_required_publisher)],
)
def get_teacher_admin_list():
    return load_store_or_503()


@router.post(
    "/admin/save",
    response_model=TeacherAdminResponse,
    dependencies=[Depends(login_required_publisher)],
)
def save_teacher_admin_record(data: TeacherAdminSaveRequest):
    store = load_store_or_503()
    existing = _find_record(store, data.id) if data.id else None
    teacher_id = _resolve_teacher_id(data, existing, store)
    source_config = _normalize_source_config(data.source_config)
    _validate_admin_save(data, store, existing, teacher_id, source_config)
    published = _build_published_item(teacher_id, data.published, source_config)
    field_sources = data.field_sources or (existing.field_sources if existing else {})
    draft = _draft_after_manual_save(existing, source_config)
    sort_order = _resolve_sort_order(data, existing, store)
    record = refresh_draft_against_published(
        TeacherAdminRecord(
            id=teacher_id,
            enabled=data.enabled,
            sort_order=sort_order,
            published=published,
            source_config=source_config,
            field_sources=field_sources,
            draft=draft,
            updated_at=now_iso(),
        )
    )
    next_items = [item for item in store.items if item.id != teacher_id]
    next_items.append(record)
    next_store = TeacherStore(items=next_items, meta=_touch_meta(store.meta, "教师资料已保存。"))
    write_store_or_503(next_store)
    return load_store_or_503()


@router.delete(
    "/admin/{teacher_id}",
    response_model=TeacherAdminDeleteResponse,
    dependencies=[Depends(login_required_publisher)],
)
def delete_teacher_admin_record(teacher_id: str):
    store = load_store_or_503()
    next_items = [item for item in store.items if item.id != teacher_id]

    if len(next_items) == len(store.items):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Teacher not found",
        )

    next_store = TeacherStore(items=next_items, meta=_touch_meta(store.meta, "教师资料已删除。"))
    write_store_or_503(next_store)
    return TeacherAdminDeleteResponse(ok=True, meta=next_store.meta)


@router.post(
    "/admin/sync",
    response_model=TeacherAdminResponse,
    dependencies=[Depends(login_required_publisher)],
)
def sync_teacher_admin_records(data: TeacherAdminSyncRequest):
    store = load_store_or_503()
    target_ids = {data.id} if data.id else None

    if data.id and _find_record(store, data.id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Teacher not found",
        )

    sync_result = sync_teacher_store(store, target_ids=target_ids)
    write_store_or_503(sync_result.data)
    return load_store_or_503()


@router.post(
    "/admin/publish",
    response_model=TeacherAdminResponse,
    dependencies=[Depends(login_required_publisher)],
)
def publish_teacher_sync_draft(data: TeacherAdminPublishRequest):
    store = load_store_or_503()
    record = _find_record(store, data.id)

    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Teacher not found",
        )

    next_items = [
        apply_draft_changes(item, fields=data.fields) if item.id == data.id else item
        for item in store.items
    ]
    next_store = TeacherStore(items=next_items, meta=_touch_meta(store.meta, "同步建议已发布。"))
    write_store_or_503(next_store)
    return load_store_or_503()


@router.post(
    "/admin/discard",
    response_model=TeacherAdminResponse,
    dependencies=[Depends(login_required_publisher)],
)
def discard_teacher_sync_draft(data: TeacherAdminPublishRequest):
    store = load_store_or_503()
    record = _find_record(store, data.id)

    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Teacher not found",
        )

    next_items = [
        discard_draft(item) if item.id == data.id else item
        for item in store.items
    ]
    next_store = TeacherStore(items=next_items, meta=_touch_meta(store.meta, "同步建议已忽略。"))
    write_store_or_503(next_store)
    return load_store_or_503()


@router.post(
    "/sync",
    response_model=TeacherAdminResponse,
    dependencies=[Depends(login_required_publisher)],
)
def sync_teachers():
    return sync_teacher_admin_records(TeacherAdminSyncRequest())


def _find_record(store: TeacherStore, teacher_id: str) -> TeacherAdminRecord | None:
    return next((item for item in store.items if item.id == teacher_id), None)


def _draft_after_manual_save(
    existing: TeacherAdminRecord | None,
    source_config: TeacherSourceConfig,
) -> TeacherDraft:
    if existing is None:
        return TeacherDraft()

    if existing.source_config.standard_homepage_url != source_config.standard_homepage_url:
        return TeacherDraft(status="idle", message="同步来源已更新，请重新同步。")

    return existing.draft


def _resolve_teacher_id(
    data: TeacherAdminSaveRequest,
    existing: TeacherAdminRecord | None,
    store: TeacherStore,
) -> str:
    if existing:
        return existing.id

    raw_id = str(data.id or data.published.get("id") or "").strip()
    if raw_id not in AUTO_ID_PLACEHOLDERS:
        return _normalize_slug(raw_id)

    homepage_slug = _standard_homepage_slug(data.source_config.standard_homepage_url)
    if homepage_slug:
        return _unique_teacher_id(_normalize_slug(homepage_slug), store)

    name = str(data.published.get("name") or "")
    if re.fullmatch(r"[a-zA-Z0-9 -]+", name.strip()):
        return _unique_teacher_id(_normalize_slug(name), store)

    return _unique_teacher_id(f"teacher-{uuid4().hex[:8]}", store)


def _normalize_slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", value.lower()).strip("-")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,63}", slug or ""):
        return f"teacher-{uuid4().hex[:8]}"

    return slug[:64]


def _standard_homepage_slug(url: str) -> str:
    match = re.match(r"^https?://person\.zju\.edu\.cn/([^/?#]+)/?$", url.strip())
    return match.group(1) if match else ""


def _unique_teacher_id(candidate: str, store: TeacherStore) -> str:
    existing_ids = {record.id for record in store.items}
    if candidate not in existing_ids:
        return candidate

    base = candidate[:58].rstrip("-") or "teacher"
    for index in range(2, 100):
        suffix = f"-{index}"
        next_id = f"{base[:64 - len(suffix)].rstrip('-')}{suffix}"
        if next_id not in existing_ids:
            return next_id

    return f"teacher-{uuid4().hex[:8]}"


def _normalize_source_config(config: TeacherSourceConfig) -> TeacherSourceConfig:
    standard_homepage_url = config.standard_homepage_url.strip()
    external_links = [
        HomepageUrl(
            label=link.label.strip(),
            url=link.url.strip(),
            type=(link.type or "profile").strip(),
        )
        for link in config.external_links
        if link.url.strip()
    ]

    if standard_homepage_url and all(link.url != standard_homepage_url for link in external_links):
        external_links.insert(
            0,
            HomepageUrl(
                label="浙大个人主页",
                url=standard_homepage_url,
                type="profile",
            ),
        )

    return TeacherSourceConfig(
        standard_homepage_url=standard_homepage_url,
        external_links=external_links,
    )


def _validate_admin_save(
    data: TeacherAdminSaveRequest,
    store: TeacherStore,
    existing: TeacherAdminRecord | None,
    teacher_id: str,
    source_config: TeacherSourceConfig,
) -> None:
    published = data.published or {}
    email = str(published.get("email") or "").strip()
    avatar_url = str(published.get("avatar_url") or "").strip()
    sort_order = _resolve_sort_order(data, existing, store)

    if sort_order < 1:
        _raise_validation_error("排序值必须是大于 0 的整数。")

    if email and not EMAIL_PATTERN.fullmatch(email):
        _raise_validation_error("邮箱格式不正确，请填写形如 name@example.com 的公开邮箱。")

    if avatar_url and not _is_public_asset_url(avatar_url):
        _raise_validation_error("头像 URL 必须是 http(s) 地址，或以 / 开头的站内资源路径。")

    if source_config.standard_homepage_url and not is_standard_homepage_url(source_config.standard_homepage_url):
        _raise_validation_error("标准浙大个人主页 URL 必须形如 https://person.zju.edu.cn/<slug>。")

    for link in source_config.external_links:
        if not _is_http_url(link.url):
            _raise_validation_error(f"外部链接 URL 格式不正确：{link.url}")

    duplicate_url = _first_duplicate_url(link.url for link in source_config.external_links)
    if duplicate_url:
        _raise_validation_error(f"外部链接重复：{duplicate_url}")

    sort_conflict = next(
        (
            item
            for item in store.items
            if item.id != teacher_id and item.sort_order == sort_order
        ),
        None,
    )
    if sort_conflict:
        _raise_validation_error(
            f"排序值 {sort_order} 已被「{sort_conflict.published.name}」使用，请调整排序。"
        )


def _resolve_sort_order(
    data: TeacherAdminSaveRequest,
    existing: TeacherAdminRecord | None,
    store: TeacherStore,
) -> int:
    if data.sort_order is not None:
        return data.sort_order

    if existing:
        return existing.sort_order

    return len(store.items) + 1


def _is_http_url(value: str) -> bool:
    parsed = urlparse(value.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _is_public_asset_url(value: str) -> bool:
    cleaned = value.strip()
    if cleaned.startswith("/"):
        return not any(char.isspace() for char in cleaned)

    return _is_http_url(cleaned)


def _first_duplicate_url(urls) -> str:
    seen: set[str] = set()

    for url in urls:
        canonical = url.strip().rstrip("/")
        if canonical in seen:
            return url

        seen.add(canonical)

    return ""


def _raise_validation_error(message: str) -> None:
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=message,
    )


def _build_published_item(
    teacher_id: str,
    raw_item: dict,
    source_config: TeacherSourceConfig,
) -> TeacherItem:
    item_data = {
        **raw_item,
        "id": teacher_id,
        "name": str(raw_item.get("name") or "未命名教师").strip(),
        "homepage_urls": source_config.external_links,
        "source_url": source_config.standard_homepage_url or _first_link_url(source_config),
        "source_status": "published",
    }
    return TeacherItem(**item_data)


def _first_link_url(config: TeacherSourceConfig) -> str:
    return next((link.url for link in config.external_links if link.url), "")


def _touch_meta(meta: TeacherMeta, note: str) -> TeacherMeta:
    return TeacherMeta(
        last_synced_at=now_iso(),
        source_status="published",
        source_url=meta.source_url,
        sync_note=note,
    )
