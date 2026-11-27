"""MySQL engine and schema bootstrap. Credentials come from the environment only."""
from __future__ import annotations

import os
import re
from pathlib import Path

from sqlalchemy import Engine, create_engine, text

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def database_url() -> str:
    url = os.environ.get("TECHCARE_DATABASE_URL")
    if not url:
        raise RuntimeError(
            "TECHCARE_DATABASE_URL is not set "
            "(e.g. mysql+pymysql://user:password@localhost:3306/techcare?charset=utf8mb4)"
        )
    return url


def get_engine(url: str | None = None) -> Engine:
    return create_engine(url or database_url(), pool_pre_ping=True, future=True)


def split_statements(sql: str) -> list[str]:
    """Split schema.sql on ';' at end of line, dropping '--' comments (full-line and inline)."""
    lines = [re.sub(r"--.*$", "", ln) for ln in sql.splitlines()]
    cleaned = "\n".join(lines)
    return [s.strip() for s in re.split(r";[ \t]*(?:\n|$)", cleaned) if s.strip()]


def init_schema(engine: Engine) -> int:
    """Create all tables and views if missing. Returns the number of statements run."""
    statements = split_statements(SCHEMA_PATH.read_text(encoding="utf-8"))
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))
    return len(statements)
