"""
职责范围：定义教师介绍功能的数据库表结构，承载公开资料、后台来源配置和同步草稿状态。
功能边界：本模块只声明 SQLAlchemy ORM 模型，不负责接口校验、远程同步解析或初始数据迁移。
"""

from sqlalchemy import Boolean, Column, Integer, String, Text

from . import Base


class TeacherRecord(Base):
    __tablename__ = "teachers"

    id = Column(String(64), primary_key=True, index=True)
    enabled = Column(Boolean, nullable=False, default=True)
    sort_order = Column(Integer, nullable=False, default=0)

    name = Column(String(100), nullable=False, default="")
    title = Column(Text, nullable=False, default="")
    affiliation = Column(Text, nullable=False, default="")
    research_areas = Column(Text, nullable=False, default="[]")
    summary = Column(Text, nullable=False, default="")
    bio = Column(Text, nullable=False, default="")
    email = Column(String(255), nullable=False, default="")
    avatar_url = Column(Text, nullable=False, default="")
    homepage_urls = Column(Text, nullable=False, default="[]")
    source_url = Column(Text, nullable=False, default="")
    source_status = Column(String(32), nullable=False, default="published")
    last_synced_at = Column(String(40), nullable=False, default="")
    sync_note = Column(Text, nullable=False, default="")
    profile_sections = Column(Text, nullable=False, default="[]")

    standard_homepage_url = Column(Text, nullable=False, default="")
    external_links = Column(Text, nullable=False, default="[]")
    field_sources = Column(Text, nullable=False, default="{}")
    draft = Column(Text, nullable=False, default="{}")
    updated_at = Column(String(40), nullable=False, default="")


class TeacherMetaState(Base):
    __tablename__ = "teacher_meta"

    id = Column(String(32), primary_key=True, default="default")
    last_synced_at = Column(String(40), nullable=False, default="")
    source_status = Column(String(32), nullable=False, default="published")
    source_url = Column(Text, nullable=False, default="")
    sync_note = Column(Text, nullable=False, default="")
