"""add teacher database storage

Revision ID: 3a9f4c7e2d10
Revises: 8e79605fd37a
Create Date: 2026-05-03 16:20:00.000000

"""
from typing import Sequence, Union

import json

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "3a9f4c7e2d10"
down_revision: Union[str, None] = "8e79605fd37a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SEED_META = {
    "last_synced_at": "2026-05-03T15:45:46+08:00",
    "source_status": "published",
    "source_url": "standard_homepage_url",
    "sync_note": "同步建议已忽略。",
}

SEED_ITEMS = [
    {
        "id": "li-song",
        "enabled": True,
        "sort_order": 1,
        "published": {
            "id": "li-song",
            "name": "李松",
            "title": "百人计划研究员 | 博士生导师",
            "affiliation": "浙江大学计算机科学与技术学院 / 网络空间安全学院",
            "research_areas": ["程序分析", "漏洞挖掘", "应用安全", "网络安全", "系统安全"],
            "summary": "浙江大学百人计划研究员、博士生导师，主要研究程序分析、漏洞挖掘与应用安全，学院教师队伍页同时列出网络安全、系统安全方向。",
            "bio": "李松现任浙江大学百人计划研究员、博士生导师，所属计算机科学与技术学院和网络空间安全学院。其公开主页以程序分析、漏洞挖掘、应用安全为主要研究方向；学院教师队伍页补充列出网络安全、系统安全。",
            "email": "songli@zju.edu.cn",
            "avatar_url": "https://pub-aec7330d95c0405db0a31a5d67a35ae6.r2.dev/li-song-avatar.png",
            "homepage_urls": [
                {"label": "个人主页", "url": "https://songli.io/", "type": "profile"},
                {
                    "label": "Google Scholar",
                    "url": "https://scholar.google.com/citations?user=BBPDISIAAAAJ&hl=en",
                    "type": "scholar",
                },
                {"label": "学院教师队伍页", "url": "https://icsr.zju.edu.cn/jsdw/list.htm", "type": "source"},
            ],
            "source_url": "https://songli.io/",
            "source_status": "published",
            "last_synced_at": "2026-04-30T11:15:15+08:00",
            "sync_note": "历史资料已作为已发布内容迁移。",
            "profile_sections": [],
        },
        "source_config": {
            "standard_homepage_url": "",
            "external_links": [
                {"label": "个人主页", "url": "https://songli.io/", "type": "profile"},
                {
                    "label": "Google Scholar",
                    "url": "https://scholar.google.com/citations?user=BBPDISIAAAAJ&hl=en",
                    "type": "scholar",
                },
                {"label": "学院教师队伍页", "url": "https://icsr.zju.edu.cn/jsdw/list.htm", "type": "source"},
            ],
        },
        "field_sources": {
            "name": "manual",
            "title": "manual",
            "affiliation": "manual",
            "research_areas": "manual",
            "summary": "manual",
            "bio": "manual",
            "email": "manual",
            "avatar_url": "manual",
        },
        "draft": {
            "status": "no_source",
            "fetched_at": "2026-05-03T14:59:18+08:00",
            "source_url": "",
            "message": "未配置标准浙大个人主页，需人工维护公开资料。",
            "extracted": {},
            "changes": [],
        },
        "updated_at": "2026-04-30T11:15:15+08:00",
    },
    {
        "id": "du-wenliang",
        "enabled": True,
        "sort_order": 2,
        "published": {
            "id": "du-wenliang",
            "name": "杜文亮",
            "title": "求是讲席教授 | 博士生导师 | ACM/IEEE Fellow",
            "affiliation": "计算机科学与技术学院",
            "research_areas": ["网络空间安全", "系统安全", "网络仿真"],
            "summary": "浙江大学求是讲席教授、博士生导师，研究方向包括网络空间安全、系统安全和网络仿真。",
            "bio": "杜文亮现任浙江大学求是讲席教授、博士生导师，个人主页列出的研究方向为网络空间安全、系统安全、网络仿真；学院教师队伍页补充其网络系统仿真、互联网、无线移动网、车联网和工控网等方向。",
            "email": "wenliangdu@zju.edu.cn",
            "avatar_url": "https://pub-aec7330d95c0405db0a31a5d67a35ae6.r2.dev/du-wenliang-avatar.jpg",
            "homepage_urls": [
                {"label": "浙大个人主页", "url": "https://person.zju.edu.cn/wenliangdu", "type": "profile"},
                {"label": "SEED Labs 主页", "url": "https://seedsecuritylabs.org/wenliangdu/", "type": "profile"},
                {"label": "学院教师队伍页", "url": "https://icsr.zju.edu.cn/jsdw/list.htm", "type": "source"},
            ],
            "source_url": "https://person.zju.edu.cn/wenliangdu",
            "source_status": "published",
            "last_synced_at": "2026-04-30T20:59:01+08:00",
            "sync_note": "同步建议已审核发布。",
            "profile_sections": [],
        },
        "source_config": {
            "standard_homepage_url": "https://person.zju.edu.cn/wenliangdu",
            "external_links": [
                {"label": "浙大个人主页", "url": "https://person.zju.edu.cn/wenliangdu", "type": "profile"},
                {"label": "SEED Labs 主页", "url": "https://seedsecuritylabs.org/wenliangdu/", "type": "profile"},
                {"label": "学院教师队伍页", "url": "https://icsr.zju.edu.cn/jsdw/list.htm", "type": "source"},
            ],
        },
        "field_sources": {
            "name": "manual",
            "title": "manual",
            "affiliation": "synced",
            "research_areas": "synced",
            "summary": "synced",
            "bio": "synced",
            "email": "manual",
            "avatar_url": "manual",
        },
        "draft": {
            "status": "ignored",
            "fetched_at": "2026-05-03T14:59:30+08:00",
            "source_url": "https://person.zju.edu.cn/wenliangdu",
            "message": "同步建议已忽略，公开资料保持不变。",
            "extracted": {},
            "changes": [],
        },
        "updated_at": "2026-04-30T20:59:01+08:00",
    },
    {
        "id": "lin-feng",
        "enabled": True,
        "sort_order": 3,
        "published": {
            "id": "lin-feng",
            "name": "林峰",
            "title": "百人计划研究员 | 博士生导师",
            "affiliation": "计算机科学与技术学院",
            "research_areas": ["智能网联车安全", "物联网安全", "人工智能安全", "无线感知攻防", "生物识别身份认证"],
            "summary": "浙江大学百人计划研究员、博士生导师，研究方向包括智能网联车安全、物联网安全、人工智能安全、无线感知攻防和生物识别身份认证。",
            "bio": "林峰现任浙江大学百人计划研究员、博士生导师，个人主页列出的研究方向为智能网联车安全、物联网安全、人工智能安全、无线感知攻防和生物识别身份认证。",
            "email": "flin@zju.edu.cn",
            "avatar_url": "https://pub-aec7330d95c0405db0a31a5d67a35ae6.r2.dev/lin-feng-avatar.jpg",
            "homepage_urls": [
                {"label": "浙大个人主页", "url": "https://person.zju.edu.cn/flin", "type": "profile"},
                {"label": "个人主页", "url": "https://flin.group/", "type": "profile"},
                {"label": "学院教师队伍页", "url": "https://icsr.zju.edu.cn/jsdw/list.htm", "type": "source"},
            ],
            "source_url": "https://person.zju.edu.cn/flin",
            "source_status": "published",
            "last_synced_at": "2026-04-30T20:59:01+08:00",
            "sync_note": "同步建议已审核发布。",
            "profile_sections": [],
        },
        "source_config": {
            "standard_homepage_url": "https://person.zju.edu.cn/flin",
            "external_links": [
                {"label": "浙大个人主页", "url": "https://person.zju.edu.cn/flin", "type": "profile"},
                {"label": "个人主页", "url": "https://flin.group/", "type": "profile"},
                {"label": "学院教师队伍页", "url": "https://icsr.zju.edu.cn/jsdw/list.htm", "type": "source"},
            ],
        },
        "field_sources": {
            "name": "manual",
            "title": "manual",
            "affiliation": "manual",
            "research_areas": "manual",
            "summary": "manual",
            "bio": "manual",
            "email": "manual",
            "avatar_url": "manual",
        },
        "draft": {
            "status": "applied",
            "fetched_at": "2026-04-30T20:59:01+08:00",
            "source_url": "https://person.zju.edu.cn/flin",
            "message": "同步建议已发布。",
            "extracted": {
                "name": "林峰",
                "title": "百人计划研究员 | 博士生导师",
                "affiliation": "计算机科学与技术学院",
                "email": "flin@zju.edu.cn",
                "research_areas": ["智能网联车安全", "物联网安全", "人工智能安全", "无线感知攻防", "生物识别身份认证"],
                "summary": "浙江大学百人计划研究员、博士生导师，研究方向包括智能网联车安全、物联网安全、人工智能安全、无线感知攻防和生物识别身份认证。",
                "bio": "林峰现任浙江大学百人计划研究员、博士生导师，个人主页列出的研究方向为智能网联车安全、物联网安全、人工智能安全、无线感知攻防和生物识别身份认证。",
            },
            "changes": [],
        },
        "updated_at": "2026-04-30T20:59:51+08:00",
    },
    {
        "id": "shen-dakun",
        "enabled": True,
        "sort_order": 4,
        "published": {
            "id": "shen-dakun",
            "name": "申大坤",
            "title": "研究员",
            "affiliation": "浙江大学网络空间安全学院",
            "research_areas": ["系统安全", "IoT 安全", "软件供应链"],
            "summary": "浙江大学网络空间安全学院研究员，研究方向包括系统安全、IoT 安全和软件供应链。",
            "bio": "申大坤现任浙江大学网络空间安全学院研究员，学院教师队伍页列出的研究方向为系统安全、IoT 安全和软件供应链。当前公开邮箱和个人主页入口待进一步补充。",
            "email": "",
            "avatar_url": "https://pub-aec7330d95c0405db0a31a5d67a35ae6.r2.dev/shen-dakun-avatar.png",
            "homepage_urls": [
                {"label": "学院教师队伍页", "url": "https://icsr.zju.edu.cn/jsdw/list.htm", "type": "source"},
            ],
            "source_url": "https://icsr.zju.edu.cn/jsdw/list.htm",
            "source_status": "published",
            "last_synced_at": "2026-04-30T11:15:15+08:00",
            "sync_note": "历史资料已作为已发布内容迁移。",
            "profile_sections": [],
        },
        "source_config": {
            "standard_homepage_url": "",
            "external_links": [
                {"label": "学院教师队伍页", "url": "https://icsr.zju.edu.cn/jsdw/list.htm", "type": "source"},
            ],
        },
        "field_sources": {
            "name": "manual",
            "title": "manual",
            "affiliation": "manual",
            "research_areas": "manual",
            "summary": "manual",
            "bio": "manual",
            "email": "manual",
            "avatar_url": "manual",
        },
        "draft": {
            "status": "no_source",
            "fetched_at": "2026-04-30T20:59:01+08:00",
            "source_url": "",
            "message": "未配置标准浙大个人主页，需人工维护公开资料。",
            "extracted": {},
            "changes": [],
        },
        "updated_at": "2026-04-30T11:15:15+08:00",
    },
]


def upgrade() -> None:
    """Upgrade schema."""
    bind = op.get_bind()
    table_names = set(sa.inspect(bind).get_table_names())

    if "teacher_meta" not in table_names:
        _create_teacher_meta_table()
        table_names.add("teacher_meta")

    if "teachers" not in table_names:
        _create_teachers_table()
        table_names.add("teachers")
    else:
        index_names = {index["name"] for index in sa.inspect(bind).get_indexes("teachers")}
        if "ix_teachers_id" not in index_names:
            op.create_index(op.f("ix_teachers_id"), "teachers", ["id"], unique=False)

    _seed_teacher_meta_if_empty(bind)
    _seed_teachers_if_empty(bind)


def downgrade() -> None:
    """Downgrade schema."""
    bind = op.get_bind()
    table_names = set(sa.inspect(bind).get_table_names())

    if "teachers" in table_names:
        index_names = {index["name"] for index in sa.inspect(bind).get_indexes("teachers")}
        if "ix_teachers_id" in index_names:
            op.drop_index(op.f("ix_teachers_id"), table_name="teachers")
        op.drop_table("teachers")

    if "teacher_meta" in table_names:
        op.drop_table("teacher_meta")


def _create_teacher_meta_table() -> None:
    op.create_table(
        "teacher_meta",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("last_synced_at", sa.String(length=40), nullable=False),
        sa.Column("source_status", sa.String(length=32), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("sync_note", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def _create_teachers_table() -> None:
    op.create_table(
        "teachers",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("affiliation", sa.Text(), nullable=False),
        sa.Column("research_areas", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("bio", sa.Text(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("avatar_url", sa.Text(), nullable=False),
        sa.Column("homepage_urls", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("source_status", sa.String(length=32), nullable=False),
        sa.Column("last_synced_at", sa.String(length=40), nullable=False),
        sa.Column("sync_note", sa.Text(), nullable=False),
        sa.Column("profile_sections", sa.Text(), nullable=False),
        sa.Column("standard_homepage_url", sa.Text(), nullable=False),
        sa.Column("external_links", sa.Text(), nullable=False),
        sa.Column("field_sources", sa.Text(), nullable=False),
        sa.Column("draft", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.String(length=40), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_teachers_id"), "teachers", ["id"], unique=False)


def _seed_teacher_meta_if_empty(bind) -> None:
    has_default_meta = bind.execute(
        sa.text("select count(*) from teacher_meta where id = :id"),
        {"id": "default"},
    ).scalar()
    if has_default_meta:
        return

    teacher_meta = sa.table(
        "teacher_meta",
        sa.column("id", sa.String),
        sa.column("last_synced_at", sa.String),
        sa.column("source_status", sa.String),
        sa.column("source_url", sa.Text),
        sa.column("sync_note", sa.Text),
    )
    op.bulk_insert(teacher_meta, [{"id": "default", **SEED_META}])


def _seed_teachers_if_empty(bind) -> None:
    teacher_count = bind.execute(sa.text("select count(*) from teachers")).scalar()
    if teacher_count:
        return

    teachers = sa.table(
        "teachers",
        sa.column("id", sa.String),
        sa.column("enabled", sa.Boolean),
        sa.column("sort_order", sa.Integer),
        sa.column("name", sa.String),
        sa.column("title", sa.Text),
        sa.column("affiliation", sa.Text),
        sa.column("research_areas", sa.Text),
        sa.column("summary", sa.Text),
        sa.column("bio", sa.Text),
        sa.column("email", sa.String),
        sa.column("avatar_url", sa.Text),
        sa.column("homepage_urls", sa.Text),
        sa.column("source_url", sa.Text),
        sa.column("source_status", sa.String),
        sa.column("last_synced_at", sa.String),
        sa.column("sync_note", sa.Text),
        sa.column("profile_sections", sa.Text),
        sa.column("standard_homepage_url", sa.Text),
        sa.column("external_links", sa.Text),
        sa.column("field_sources", sa.Text),
        sa.column("draft", sa.Text),
        sa.column("updated_at", sa.String),
    )
    op.bulk_insert(teachers, [_teacher_row(item) for item in SEED_ITEMS])


def _teacher_row(record: dict) -> dict:
    published = record["published"]
    source_config = record["source_config"]
    return {
        "id": record["id"],
        "enabled": record["enabled"],
        "sort_order": record["sort_order"],
        "name": published["name"],
        "title": published["title"],
        "affiliation": published["affiliation"],
        "research_areas": _json_dump(published["research_areas"]),
        "summary": published["summary"],
        "bio": published["bio"],
        "email": published["email"],
        "avatar_url": published["avatar_url"],
        "homepage_urls": _json_dump(published["homepage_urls"]),
        "source_url": published["source_url"],
        "source_status": published["source_status"],
        "last_synced_at": published["last_synced_at"],
        "sync_note": published["sync_note"],
        "profile_sections": _json_dump(published["profile_sections"]),
        "standard_homepage_url": source_config["standard_homepage_url"],
        "external_links": _json_dump(source_config["external_links"]),
        "field_sources": _json_dump(record["field_sources"]),
        "draft": _json_dump(record["draft"]),
        "updated_at": record["updated_at"],
    }


def _json_dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
