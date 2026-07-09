"""启动时补齐已有 SQLite 表结构（create_all 不会 ALTER 已有表）。"""

from sqlalchemy import inspect, text

from models import engine


def ensure_schema_updates() -> None:
    inspector = inspect(engine)
    if "interview" in inspector.get_table_names():
        columns = {col["name"] for col in inspector.get_columns("interview")}
        if "is_pinned" not in columns:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "ALTER TABLE interview ADD COLUMN is_pinned BOOLEAN NOT NULL DEFAULT 0"
                    )
                )
