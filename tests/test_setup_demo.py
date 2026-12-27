"""Tests for scripts/setup_demo.py: the approvals file and its replay."""
from __future__ import annotations

import dataclasses
from decimal import Decimal

import pytest
from sqlalchemy import text

from backend.db.seed import import_catalog
from backend.models.catalog import load_catalog_csv
from scripts.setup_demo import ReplayError, load_approvals, replay_approvals
from tests.conftest import CATALOG, VERIFIED, raw_rows


def test_approvals_cover_exactly_the_verified_products():
    approved = {a.product_id for a in load_approvals()}
    verified = {r["product_id"] for r in raw_rows(VERIFIED)}
    assert approved == verified


def test_hand_set_prices_have_no_source_price():
    by_id = {a.product_id: a for a in load_approvals()}
    assert by_id["TAB-003"].source_price_ils is None
    assert by_id["ACC-001"].source_price_ils is None
    assert by_id["PHN-001"].source_price_ils == Decimal("3800.00")
    assert by_id["PHN-001"].price_ils == Decimal("4180.00")


@pytest.mark.parametrize("bad_line, message", [
    ("PHN-001,3800.00,-5,Sameh,2026-12-25", "positive"),
    ("PHN-001,3800.00,4180.005,Sameh,2026-12-25", "2 decimals"),
    ("PHN-001,abc,4180.00,Sameh,2026-12-25", "not a number"),
    ("PHN-001,3800.00,4180.00,,2026-12-25", "reviewer"),
])
def test_bad_rows_are_rejected(tmp_path, bad_line, message):
    path = tmp_path / "approvals.csv"
    path.write_text("product_id,source_price_ils,price_ils,reviewer,approved_on\n" + bad_line + "\n",
                    encoding="utf-8")
    with pytest.raises(ReplayError, match=message):
        load_approvals(path)


def test_duplicate_product_is_rejected(tmp_path):
    path = tmp_path / "approvals.csv"
    line = "PHN-001,3800.00,4180.00,Sameh,2026-12-25\n"
    path.write_text("product_id,source_price_ils,price_ils,reviewer,approved_on\n" + line + line,
                    encoding="utf-8")
    with pytest.raises(ReplayError, match="duplicate"):
        load_approvals(path)


def test_wrong_columns_are_rejected(tmp_path):
    path = tmp_path / "approvals.csv"
    path.write_text("product_id,price_ils\nPHN-001,4180.00\n", encoding="utf-8")
    with pytest.raises(ReplayError, match="columns"):
        load_approvals(path)


def _count_visible(engine) -> int:
    with engine.connect() as conn:
        return conn.execute(text("SELECT COUNT(*) FROM v_customer_demo_selling_prices")).scalar_one()


def test_replay_approves_all_and_is_repeatable(db):
    import_catalog(db, load_catalog_csv(CATALOG))
    approvals = load_approvals()
    with db.begin() as conn:
        assert replay_approvals(conn, approvals) == (len(approvals), 0)
    assert _count_visible(db) == len(approvals)
    with db.begin() as conn:
        assert replay_approvals(conn, approvals) == (0, len(approvals))


def test_replay_refuses_when_the_source_price_changed_and_approves_nothing(db):
    import_catalog(db, load_catalog_csv(CATALOG))
    approvals = load_approvals()
    stale = [dataclasses.replace(a, source_price_ils=Decimal("999.00")) if a.product_id == "ACC-002" else a
             for a in approvals]
    with pytest.raises(ReplayError, match="source data changed"):
        with db.begin() as conn:
            replay_approvals(conn, stale)
    assert _count_visible(db) == 0


def test_replay_refuses_to_overwrite_a_different_approved_price(db):
    import_catalog(db, load_catalog_csv(CATALOG))
    approvals = load_approvals()
    with db.begin() as conn:
        replay_approvals(conn, approvals)
        conn.execute(text("UPDATE product_demo_prices SET selling_price_ils = 999 WHERE product_id = 'PHN-001'"))
    with pytest.raises(ReplayError, match="already approved"):
        with db.begin() as conn:
            replay_approvals(conn, approvals)


def test_replay_refuses_an_unverified_product(db):
    import_catalog(db, load_catalog_csv(CATALOG))
    candidate = next(r["product_id"] for r in raw_rows(CATALOG) if r["verification_status"] == "candidate")
    row = load_approvals()[0]
    fake = dataclasses.replace(row, product_id=candidate, source_price_ils=None)
    with db.connect() as conn:
        state = conn.execute(text("SELECT proposed_price_ils FROM product_demo_prices WHERE product_id = :p"),
                             {"p": candidate}).scalar()
    fake = dataclasses.replace(fake, source_price_ils=state)
    with pytest.raises(ReplayError, match="verified"):
        with db.begin() as conn:
            replay_approvals(conn, [fake])
