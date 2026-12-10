"""
职责范围：定义教师介绍的公开数据、后台维护数据、审核草稿契约和数据库读写。
功能边界：本模块不请求远程源站、不处理 FastAPI 路由权限，也不负责前端展示逻辑。
"""

import json
import re
from typing import Any

from pydantic import BaseModel, Field, validator
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from models import SessionLocal
from models.teachers import TeacherMetaState, TeacherRecord as TeacherRecordModel

DEFAULT_META_ID = "default"


class TeacherCacheError(Exception):
    """Raised when teacher database records cannot be read or validated."""


class HomepageUrl(BaseModel):
    label: str = ""
    url: str = ""
    type: str = "profile"


class ProfileSection(BaseModel):
    title: str = ""
    content: str = ""


class TeacherItem(BaseModel):
    id: str
    name: str
    title: str = ""
    affiliation: str = ""
    research_areas: list[str] = Field(default_factory=list)
    summary: str = ""
    bio: str = ""
    email: str = ""
    avatar_url: str = ""
    homepage_urls: list[HomepageUrl] = Field(default_factory=list)
    source_url: str = ""
    source_status: str = "published"
    last_synced_at: str = ""
    sync_note: str = ""
    profile_sections: list[ProfileSection] = Field(default_factory=list)

    @validator("id")
    def validate_teacher_id(cls, value: str) -> str:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,63}", value):
            raise ValueError("teacher id must be a lowercase slug")
        return value

    @validator("research_areas", pre=True)
    def normalize_research_areas(cls, value):
        if isinstance(value, str):
            return [part.strip() for part in re.split(r"[、，,;；]+", value) if part.strip()]
        return value or []


class TeacherMeta(BaseModel):
    last_synced_at: str = ""
    source_status: str = "published"
    source_url: str = ""
    sync_note: str = ""


class PublicTeacherItem(BaseModel):
    id: str
    name: str
    title: str = ""
    affiliation: str = ""
    research_areas: list[str] = Field(default_factory=list)
    summary: str = ""
    bio: str = ""
    email: str = ""
    avatar_url: str = ""
    homepage_urls: list[HomepageUrl] = Field(default_factory=list)
    source_url: str = ""
    last_synced_at: str = ""
    profile_sections: list[ProfileSection] = Field(default_factory=list)


class PublicTeacherMeta(BaseModel):
    last_synced_at: str = ""


class PublicTeacherListResponse(BaseModel):
    items: list[PublicTeacherItem]
    meta: PublicTeacherMeta


class PublicTeacherDetailResponse(BaseModel):
    item: PublicTeacherItem
    meta: PublicTeacherMeta


class TeacherSourceConfig(BaseModel):
    standard_homepage_url: str = ""
    external_links: list[HomepageUrl] = Field(default_factory=list)


class TeacherDraftChange(BaseModel):
    field: str
    label: str = ""
    current: Any = None
    proposed: Any = None


class TeacherDraft(BaseModel):
    status: str = "idle"
    fetched_at: str = ""
    source_url: str = ""
    message: str = ""
    extracted: dict[str, Any] = Field(default_factory=dict)
    changes: list[TeacherDraftChange] = Field(default_factory=list)


class TeacherAdminRecord(BaseModel):
    id: str
    enabled: bool = True
    sort_order: int = 0
    published: TeacherItem
    source_config: TeacherSourceConfig = Field(default_factory=TeacherSourceConfig)
    field_sources: dict[str, str] = Field(default_factory=dict)
    draft: TeacherDraft = Field(default_factory=TeacherDraft)
    updated_at: str = ""

    @validator("id")
    def validate_record_id(cls, value: str) -> str:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,63}", value):
            raise ValueError("teacher id must be a lowercase slug")
        return value


class TeacherStore(BaseModel):
    items: list[TeacherAdminRecord]
    meta: TeacherMeta = Field(default_factory=TeacherMeta)


class TeacherAdminResponse(TeacherStore):
    pass


class TeacherSyncResponse(BaseModel):
    ok: bool = True
    items: list[TeacherAdminRecord]
    meta: TeacherMeta


def load_teacher_store(db: Session | None = None) -> TeacherStore:
    owns_session = db is None
    session = db or SessionLocal()

    try:
        rows = (
            session.query(TeacherRecordModel)
            .order_by(
                TeacherRecordModel.sort_order.asc(),
                TeacherRecordModel.name.asc(),
                TeacherRecordModel.id.asc(),
            )
            .all()
        )
        meta_row = session.query(TeacherMetaState).filter_by(id=DEFAULT_META_ID).first()
        return normalize_teacher_store(
            TeacherStore(
                items=[_admin_record_from_model(row) for row in rows],
                meta=_meta_from_model(meta_row),
            )
        )
    except (SQLAlchemyError, ValueError, TypeError) as exc:
        raise TeacherCacheError(f"Teachers database failed validation: {exc}") from exc
    finally:
        if owns_session:
            session.close()


def write_teacher_store(data: TeacherStore, db: Session | None = None) -> None:
    owns_session = db is None
    session = db or SessionLocal()
    store = normalize_teacher_store(data)

    try:
        existing_rows = {
            row.id: row
            for row in session.query(TeacherRecordModel).all()
        }
        next_ids = [record.id for record in store.items]

        if next_ids:
            (
                session.query(TeacherRecordModel)
                .filter(~TeacherRecordModel.id.in_(next_ids))
                .delete(synchronize_session=False)
            )
        else:
            session.query(TeacherRecordModel).delete(synchronize_session=False)

        for record in store.items:
            row = existing_rows.get(record.id)
            if row is None:
                row = TeacherRecordModel(id=record.id)
                session.add(row)
            _populate_teacher_row(row, record)

        meta_row = session.query(TeacherMetaState).filter_by(id=DEFAULT_META_ID).first()
        if meta_row is None:
            meta_row = TeacherMetaState(id=DEFAULT_META_ID)
            session.add(meta_row)
        _populate_meta_row(meta_row, store.meta)

        session.commit()
    except Exception as exc:
        session.rollback()
        raise TeacherCacheError(f"Teachers database write failed: {exc}") from exc
    finally:
        if owns_session:
            session.close()


def load_teachers_data(db: Session | None = None) -> PublicTeacherListResponse:
    return public_response_from_store(load_teacher_store(db))


def _admin_record_from_model(row: TeacherRecordModel) -> TeacherAdminRecord:
    published = TeacherItem(
        id=row.id,
        name=row.name or "",
        title=row.title or "",
        affiliation=row.affiliation or "",
        research_areas=_json_load(row.research_areas, []),
        summary=row.summary or "",
        bio=row.bio or "",
        email=row.email or "",
        avatar_url=row.avatar_url or "",
        homepage_urls=_json_load(row.homepage_urls, []),
        source_url=row.source_url or "",
        source_status=row.source_status or "published",
        last_synced_at=row.last_synced_at or "",
        sync_note=row.sync_note or "",
        profile_sections=_json_load(row.profile_sections, []),
    )
    source_config = TeacherSourceConfig(
        standard_homepage_url=row.standard_homepage_url or "",
        external_links=_json_load(row.external_links, []),
    )
    return TeacherAdminRecord(
        id=row.id,
        enabled=bool(row.enabled),
        sort_order=row.sort_order or 0,
        published=published,
        source_config=source_config,
        field_sources=_json_load(row.field_sources, {}),
        draft=TeacherDraft(**_json_load(row.draft, {})),
        updated_at=row.updated_at or "",
    )


def _meta_from_model(row: TeacherMetaState | None) -> TeacherMeta:
    if row is None:
        return TeacherMeta()

    return TeacherMeta(
        last_synced_at=row.last_synced_at or "",
        source_status=row.source_status or "published",
        source_url=row.source_url or "",
        sync_note=row.sync_note or "",
    )


def _populate_teacher_row(row: TeacherRecordModel, record: TeacherAdminRecord) -> None:
    published = record.published
    row.id = record.id
    row.enabled = record.enabled
    row.sort_order = record.sort_order
    row.name = published.name
    row.title = published.title
    row.affiliation = published.affiliation
    row.research_areas = _json_dump(published.research_areas)
    row.summary = published.summary
    row.bio = published.bio
    row.email = published.email
    row.avatar_url = published.avatar_url
    row.homepage_urls = _json_dump(published.homepage_urls)
    row.source_url = published.source_url
    row.source_status = published.source_status
    row.last_synced_at = published.last_synced_at
    row.sync_note = published.sync_note
    row.profile_sections = _json_dump(published.profile_sections)
    row.standard_homepage_url = record.source_config.standard_homepage_url
    row.external_links = _json_dump(record.source_config.external_links)
    row.field_sources = _json_dump(record.field_sources)
    row.draft = _json_dump(record.draft)
    row.updated_at = record.updated_at


def _populate_meta_row(row: TeacherMetaState, meta: TeacherMeta) -> None:
    row.id = DEFAULT_META_ID
    row.last_synced_at = meta.last_synced_at
    row.source_status = meta.source_status
    row.source_url = meta.source_url
    row.sync_note = meta.sync_note


def _json_load(raw_value: str | None, fallback: Any) -> Any:
    if raw_value in (None, ""):
        return fallback

    try:
        return json.loads(raw_value)
    except json.JSONDecodeError as exc:
        raise ValueError("teacher database contains invalid serialized JSON") from exc


def _json_dump(value: Any) -> str:
    return json.dumps(_json_ready(value), ensure_ascii=False, separators=(",", ":"))


def _json_ready(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return _model_dump(value)

    if isinstance(value, list):
        return [_json_ready(item) for item in value]

    if isinstance(value, dict):
        return {key: _json_ready(item) for key, item in value.items()}

    return value


def public_response_from_store(store: TeacherStore) -> PublicTeacherListResponse:
    public_items = []
    for record in normalize_teacher_store(store).items:
        if not record.enabled:
            continue

        item = record.published.copy(deep=True)
        item.id = record.id
        item.homepage_urls = record.source_config.external_links
        item.source_url = _public_source_url(record)
        public_item_data = _model_dump(item)
        public_item_data.pop("source_status", None)
        public_item_data.pop("sync_note", None)
        public_items.append(PublicTeacherItem(**public_item_data))

    return PublicTeacherListResponse(
        items=public_items,
        meta=PublicTeacherMeta(last_synced_at=store.meta.last_synced_at),
    )


def normalize_teacher_store(data: TeacherStore) -> TeacherStore:
    normalized_items = []
    seen_ids: set[str] = set()

    for index, record in enumerate(data.items):
        if record.id in seen_ids:
            continue

        seen_ids.add(record.id)
        normalized_items.append(normalize_admin_record(record, fallback_order=index))

    normalized_items.sort(key=lambda item: (item.sort_order, item.published.name, item.id))
    return TeacherStore(items=normalized_items, meta=data.meta)


def normalize_admin_record(record: TeacherAdminRecord, fallback_order: int = 0) -> TeacherAdminRecord:
    normalized = record.copy(deep=True)
    normalized.published.id = normalized.id
    normalized.published.homepage_urls = normalized.source_config.external_links
    normalized.published.source_url = _public_source_url(normalized)

    if normalized.sort_order == 0:
        normalized.sort_order = fallback_order + 1

    return normalized


def is_standard_homepage_url(url: str) -> bool:
    return bool(re.match(r"^https?://person\.zju\.edu\.cn/[^/?#]+/?$", url.strip()))


def _public_source_url(record: TeacherAdminRecord) -> str:
    if record.source_config.standard_homepage_url:
        return record.source_config.standard_homepage_url

    first_link = next((link.url for link in record.source_config.external_links if link.url), "")
    return first_link or record.published.source_url


def _model_dump(model: BaseModel) -> dict[str, Any]:
    if hasattr(model, "model_dump"):
        return model.model_dump()

    return model.dict()
