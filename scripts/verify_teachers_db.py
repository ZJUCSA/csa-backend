"""
职责范围：验证教师数据库记录能被后端教师 API 读取，并满足公开投影和后台维护数据的基础契约。
功能边界：本脚本只做本地数据库的可重复校验，不启动服务、不请求远程源站、不验证管理员登录流程。
"""

import sys
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from routes.teachers import (
    TeacherAdminSaveRequest,
    _draft_after_manual_save,
    _normalize_source_config,
    _resolve_teacher_id,
    _validate_admin_save,
    get_teacher_detail,
)
from models import Base, SessionLocal
from models.teachers import TeacherMetaState, TeacherRecord
from services.teachers_cache import (
    TeacherSourceConfig,
    load_teacher_store,
    load_teachers_data,
    write_teacher_store,
)


EXPECTED_IDS = ["li-song", "du-wenliang", "lin-feng", "shen-dakun"]
EXPECTED_AVATAR_URLS = {
    "li-song": "https://pub-aec7330d95c0405db0a31a5d67a35ae6.r2.dev/li-song-avatar.png",
    "du-wenliang": "https://pub-aec7330d95c0405db0a31a5d67a35ae6.r2.dev/du-wenliang-avatar.jpg",
    "lin-feng": "https://pub-aec7330d95c0405db0a31a5d67a35ae6.r2.dev/lin-feng-avatar.jpg",
    "shen-dakun": "https://pub-aec7330d95c0405db0a31a5d67a35ae6.r2.dev/shen-dakun-avatar.png",
}


def main():
    db = SessionLocal()
    try:
        assert db.query(TeacherRecord).count() == len(EXPECTED_IDS)
        assert db.query(TeacherMetaState).filter_by(id="default").first() is not None
    finally:
        db.close()

    store = load_teacher_store()
    assert all(record.published.id == record.id for record in store.items)
    assert all(record.source_config.external_links == record.published.homepage_urls for record in store.items)
    assert {
        record.id: record.published.avatar_url
        for record in store.items
    } == EXPECTED_AVATAR_URLS
    verify_database_round_trip(store)

    data = load_teachers_data()
    ids = [item.id for item in data.items]

    assert ids == EXPECTED_IDS, f"unexpected teacher ids: {ids}"
    assert data.meta.last_synced_at
    assert all(not hasattr(item, "source_status") for item in data.items)
    assert all(not hasattr(item, "sync_note") for item in data.items)

    for teacher_id in EXPECTED_IDS:
        detail = get_teacher_detail(teacher_id)
        assert detail.item.id == teacher_id
        assert detail.item.name
        assert detail.item.title
        assert detail.item.source_url

    request = TeacherAdminSaveRequest(
        id="",
        published={"id": "teacher-temp", "name": "新增教师"},
        source_config=TeacherSourceConfig(
            standard_homepage_url="https://person.zju.edu.cn/newteacher"
        ),
    )
    generated_id = _resolve_teacher_id(request, None, store)
    assert generated_id == "newteacher"

    changed_source_draft = _draft_after_manual_save(
        store.items[1],
        TeacherSourceConfig(standard_homepage_url="https://person.zju.edu.cn/changed"),
    )
    assert changed_source_draft.status == "idle"

    invalid_requests = [
        TeacherAdminSaveRequest(
            id="bad-email",
            sort_order=10,
            published={"id": "bad-email", "name": "邮箱错误", "email": "bad-email"},
        ),
        TeacherAdminSaveRequest(
            id="bad-source",
            sort_order=11,
            published={"id": "bad-source", "name": "主页错误"},
            source_config=TeacherSourceConfig(
                standard_homepage_url="https://example.com/not-zju"
            ),
        ),
        TeacherAdminSaveRequest(
            id="bad-link",
            sort_order=12,
            published={"id": "bad-link", "name": "链接错误"},
            source_config=TeacherSourceConfig(
                external_links=[{"label": "主页", "url": "not-a-url"}]
            ),
        ),
        TeacherAdminSaveRequest(
            id="dup-link",
            sort_order=13,
            published={"id": "dup-link", "name": "链接重复"},
            source_config=TeacherSourceConfig(
                external_links=[
                    {"label": "主页", "url": "https://example.com/profile"},
                    {"label": "重复主页", "url": "https://example.com/profile/"},
                ]
            ),
        ),
        TeacherAdminSaveRequest(
            id="sort-conflict",
            sort_order=store.items[0].sort_order,
            published={"id": "sort-conflict", "name": "排序冲突"},
        ),
        TeacherAdminSaveRequest(
            id="bad-sort",
            sort_order=0,
            published={"id": "bad-sort", "name": "排序错误"},
        ),
    ]

    for invalid_request in invalid_requests:
        source_config = _normalize_source_config(invalid_request.source_config)
        try:
            _validate_admin_save(
                invalid_request,
                store,
                None,
                invalid_request.id,
                source_config,
            )
        except HTTPException as exc:
            assert exc.status_code == 422
        else:
            raise AssertionError("invalid admin save request should return 422")

    try:
        get_teacher_detail("not-found")
    except HTTPException as exc:
        assert exc.status_code == 404
    else:
        raise AssertionError("missing teacher detail should return 404")

    print("teachers database verification passed")


def verify_database_round_trip(store):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine, tables=[TeacherMetaState.__table__, TeacherRecord.__table__])
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSession()
    try:
        write_teacher_store(store, db)
        loaded = load_teacher_store(db)
        assert [record.id for record in loaded.items] == EXPECTED_IDS
        assert loaded.meta.last_synced_at == store.meta.last_synced_at
        assert loaded.items[1].draft.status == store.items[1].draft.status
    finally:
        db.close()


if __name__ == "__main__":
    main()
