"""Shared fixtures. DB tests need MySQL 8.0.19+ and TECHCARE_TEST_DATABASE_URL, e.g.

  export TECHCARE_TEST_DATABASE_URL='mysql+pymysql://USER:PASSWORD@127.0.0.1:3306/techcare_test?charset=utf8mb4'

The target database is DROPPED AND RECREATED between tests, so its name must contain "test".
"""
from __future__ import annotations

import csv
import os
from pathlib import Path

import pytest
from sqlalchemy import text

from backend.db.connection import get_engine, init_schema

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "data" / "catalog" / "products_candidates.csv"
VERIFIED = ROOT / "data" / "catalog" / "products_verified.csv"
DEMO_DIR = ROOT / "data" / "demo"


def raw_rows(path: Path = CATALOG) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


@pytest.fixture
def raw():
    """Fresh raw CSV rows keyed by product_id (mutable copies)."""
    return {r["product_id"]: dict(r) for r in raw_rows()}


@pytest.fixture(scope="session")
def _engine():
    url = os.environ.get("TECHCARE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("TECHCARE_TEST_DATABASE_URL not set (MySQL integration tests skipped)")
    engine = get_engine(url)
    name = engine.url.database or ""
    if "test" not in name.lower():
        pytest.fail(f"refusing to run destructive tests on database {name!r}: name must contain 'test'")
    yield engine
    engine.dispose()


def _reset(engine) -> None:
    with engine.connect() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        rows = conn.execute(text(
            "SELECT TABLE_NAME, TABLE_TYPE FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()"
        )).all()
        for name, kind in rows:
            conn.execute(text(f"DROP {'VIEW' if kind == 'VIEW' else 'TABLE'} IF EXISTS `{name}`"))
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
        conn.commit()
    init_schema(engine)


@pytest.fixture
def db(_engine):
    """An engine on a freshly created, empty schema."""
    _reset(_engine)
    return _engine
