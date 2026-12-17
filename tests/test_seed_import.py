"""End-to-end import of the real CSVs into MySQL: idempotency, provenance, approval and demo-data rules."""
from __future__ import annotations

import json
import shutil
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from backend.db.review import approve_demo_selling_price, approve_product
from backend.db.seed import crosscheck_verified, import_catalog, import_demo_data
from backend.models.catalog import CatalogValidationError, VerificationStatus, load_catalog_csv
from scripts import seed_catalog
from tests.conftest import CATALOG, DEMO_DIR, VERIFIED


def scalar(engine, sql, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar_one()


@pytest.fixture
def rows():
    return load_catalog_csv(CATALOG)


@pytest.fixture
def seeded(db, rows):
    import_catalog(db, rows)
    return db


# ------------------------------------------------------------------ import basics
def test_import_loads_all_40_products_and_sources(db, rows):
    report = import_catalog(db, rows)
    assert report.processed == {"products": 40, "product_sources": 40, "product_demo_prices": 40}
    assert report.inserted == {"products": 40, "product_sources": 40, "product_demo_prices": 40}
    assert scalar(db, "SELECT COUNT(*) FROM products") == 40
    assert scalar(db, "SELECT COUNT(*) FROM product_sources") == 40
    assert scalar(db, "SELECT COUNT(*) FROM product_demo_prices") == 40


def test_category_and_status_split(seeded):
    with seeded.connect() as conn:
        cats = dict(conn.execute(text("SELECT category, COUNT(*) FROM products GROUP BY category")).all())
        status = dict(conn.execute(text("SELECT verification_status, COUNT(*) FROM products GROUP BY 1")).all())
    assert cats == {"laptop": 16, "smartphone": 10, "tablet": 6, "accessory": 8}
    assert status == {"verified": 30, "candidate": 10}


def test_reimport_is_idempotent(db, rows):
    import_catalog(db, rows)
    second = import_catalog(db, rows)
    assert second.inserted == {"products": 0, "product_sources": 0, "product_demo_prices": 0}
    third = import_catalog(db, rows)
    assert third.inserted == {"products": 0, "product_sources": 0, "product_demo_prices": 0}
    assert scalar(db, "SELECT COUNT(*) FROM products") == 40
    assert scalar(db, "SELECT COUNT(*) FROM product_sources") == 40


def test_nothing_is_approved_after_import(seeded):
    assert scalar(seeded, "SELECT COUNT(*) FROM products WHERE team_approved") == 0
    assert scalar(seeded, "SELECT COUNT(*) FROM v_customer_products") == 0
    assert scalar(seeded, "SELECT COUNT(*) FROM v_customer_price_observations") == 0
    assert scalar(seeded, "SELECT COUNT(*) FROM product_demo_prices WHERE status = 'approved'") == 0
    assert scalar(seeded, "SELECT COUNT(*) FROM product_demo_prices WHERE selling_price_ils IS NOT NULL") == 0


def test_only_confirmed_ils_sources_get_pending_proposals(seeded):
    assert scalar(seeded, "SELECT COUNT(*) FROM product_demo_prices WHERE status = 'pending'") == 34
    assert scalar(seeded, "SELECT COUNT(*) FROM product_demo_prices WHERE status = 'unavailable'") == 6
    assert scalar(seeded, "SELECT proposed_price_ils FROM product_demo_prices WHERE product_id='LAP-001'") == 4950
    assert scalar(seeded, "SELECT proposed_price_ils FROM product_demo_prices WHERE product_id='LAP-003'") == 4000
    assert scalar(seeded, "SELECT status FROM product_demo_prices WHERE product_id='ACC-001'") == "unavailable"


def test_candidates_are_marked_and_unapprovable(seeded):
    with seeded.connect() as conn:
        ids = [r[0] for r in conn.execute(text(
            "SELECT product_id FROM products WHERE verification_status = 'candidate' ORDER BY 1"))]
    assert len(ids) == 10 and all(i.startswith("LAP-") for i in ids)
    with pytest.raises(DBAPIError, match="ck_products_approval"):
        with seeded.begin() as conn:
            conn.execute(text("UPDATE products SET team_approved = TRUE, reviewed_by = 'x' WHERE product_id = :p"),
                         dict(p=ids[0]))


# ------------------------------------------------------------------ provenance and price semantics
def test_unconfirmed_currency_rows_keep_raw_display_and_no_currency(seeded):
    with seeded.connect() as conn:
        rows = conn.execute(text(
            "SELECT product_id, reference_price, currency, raw_price_display FROM product_sources "
            "WHERE currency_status = 'unconfirmed' ORDER BY product_id")).all()
    assert [(r[0], str(r[1]), r[2], r[3]) for r in rows] == [
        ("ACC-001", "300.00", None, "300.00 $"),
        ("LAP-009", "2500.00", None, "2500.00 $"),
        ("TAB-003", "2100.00", None, "2100.00 $"),
    ]


def test_missing_prices_are_null_never_zero(seeded):
    with seeded.connect() as conn:
        rows = conn.execute(text(
            "SELECT product_id, reference_price, currency FROM product_sources "
            "WHERE currency_status = 'not_listed' ORDER BY product_id")).all()
    assert [tuple(r) for r in rows] == [("LAP-007", None, None), ("LAP-010", None, None), ("LAP-012", None, None)]
    assert scalar(seeded, "SELECT COUNT(*) FROM product_sources WHERE reference_price = 0") == 0


def test_every_source_has_listing_url_and_observation_date(seeded):
    assert scalar(seeded, "SELECT COUNT(*) FROM product_sources WHERE listing_url NOT LIKE 'https://%'") == 0
    assert scalar(seeded, "SELECT COUNT(*) FROM product_sources WHERE observed_on IS NULL") == 0
    assert scalar(seeded, "SELECT COUNT(*) FROM product_sources WHERE currency_status='confirmed' AND currency IS NULL") == 0


def test_specs_roundtrip_as_json(seeded, rows):
    expected = next(r for r in rows if r.product_id == "ACC-001").other_specs
    stored = scalar(seeded, "SELECT other_specs FROM products WHERE product_id = 'ACC-001'")
    assert (json.loads(stored) if isinstance(stored, str) else stored) == expected
    assert scalar(seeded, "SELECT JSON_TYPE(other_specs) FROM products WHERE product_id = 'ACC-001'") == "OBJECT"


def test_retailer_stock_label_is_stored_only_as_source_evidence(seeded):
    with seeded.connect() as conn:
        tables = {r[0] for r in conn.execute(text(
            "SELECT TABLE_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() "
            "AND COLUMN_NAME = 'source_stock_label'"))}
    assert tables == {"product_sources"}
    assert scalar(seeded, "SELECT COUNT(*) FROM demo_inventory") == 0


# ------------------------------------------------------------------ re-import semantics
def test_reimport_preserves_human_approval(db, rows):
    import_catalog(db, rows)
    with db.begin() as conn:
        approve_product(conn, "LAP-001", "Ali")
        approve_demo_selling_price(conn, "LAP-001", "Ali")
    import_catalog(db, rows)
    assert scalar(db, "SELECT team_approved FROM products WHERE product_id='LAP-001'") == 1
    assert scalar(db, "SELECT reviewed_by FROM products WHERE product_id='LAP-001'") == "Ali"
    assert scalar(db, "SELECT status FROM product_demo_prices WHERE product_id='LAP-001'") == "approved"
    assert scalar(db, "SELECT selling_price_ils FROM product_demo_prices WHERE product_id='LAP-001'") == 4950


def test_reimport_revokes_approval_when_no_longer_verified(db, rows):
    import_catalog(db, rows)
    with db.begin() as conn:
        approve_product(conn, "LAP-001", "Ali")
    downgraded = [r.model_copy(update={"verification_status": VerificationStatus.CANDIDATE}) if r.product_id == "LAP-001" else r
                  for r in rows]
    import_catalog(db, downgraded)
    assert scalar(db, "SELECT team_approved FROM products WHERE product_id='LAP-001'") == 0
    assert scalar(db, "SELECT verification_status FROM products WHERE product_id='LAP-001'") == "candidate"


def test_changed_price_updates_in_place_and_new_date_adds_history(db, rows):
    import_catalog(db, rows)
    first = next(r for r in rows if r.product_id == "LAP-001")
    repriced = first.model_copy(update={"listed_price": first.listed_price + 10})
    import_catalog(db, [repriced])
    assert scalar(db, "SELECT COUNT(*) FROM product_sources WHERE product_id='LAP-001'") == 1
    assert scalar(db, "SELECT reference_price FROM product_sources WHERE product_id='LAP-001'") == repriced.listed_price
    later = repriced.model_copy(update={"price_checked_on": date(2026, 11, 27)})
    import_catalog(db, [later])
    assert scalar(db, "SELECT COUNT(*) FROM product_sources WHERE product_id='LAP-001'") == 2
    assert scalar(db, "SELECT COUNT(*) FROM products") == 40


def test_identity_collision_with_other_product_id_is_rejected_and_rolled_back(db, rows):
    import_catalog(db, rows[:3])
    fresh = rows[3].model_copy(update={"product_id": "LAP-098", "model": "Brand New Model"})
    clash = rows[0].model_copy(update={"product_id": "LAP-099"})   # same (brand, model, variant) as rows[0]
    with pytest.raises(CatalogValidationError, match="same \\(brand, model, variant\\)"):
        import_catalog(db, [fresh, clash])
    assert scalar(db, "SELECT COUNT(*) FROM products") == 3                  # fresh row rolled back too
    assert scalar(db, "SELECT COUNT(*) FROM products WHERE product_id = 'LAP-098'") == 0


def test_failed_import_rolls_back_everything(db, rows):
    broken = rows[:5] + [rows[5].model_copy(update={"ram_gb": 0})]   # bypasses Pydantic; DB CHECK must catch it
    with pytest.raises(DBAPIError, match="ck_products_ram"):
        import_catalog(db, broken)
    assert scalar(db, "SELECT COUNT(*) FROM products") == 0
    assert scalar(db, "SELECT COUNT(*) FROM product_sources") == 0


def test_verified_crosscheck_detects_drift(rows):
    verified = load_catalog_csv(VERIFIED)
    crosscheck_verified(rows, verified)                       # real files agree
    with pytest.raises(CatalogValidationError, match="verified export mismatch"):
        crosscheck_verified(rows, verified[:-1])
    drifted = [verified[0].model_copy(update={"brand": "Other"})] + verified[1:]
    with pytest.raises(CatalogValidationError, match="differs between"):
        crosscheck_verified(rows, drifted)


# ------------------------------------------------------------------ fictional demo data
def test_demo_data_import_is_idempotent_and_only_for_verified_products(seeded):
    first = import_demo_data(seeded, DEMO_DIR)
    assert first.inserted == {"demo_inventory": 30, "repair_services": 5, "repair_slots": 9}
    second = import_demo_data(seeded, DEMO_DIR)
    assert second.inserted == {"demo_inventory": 0, "repair_services": 0, "repair_slots": 0}
    assert scalar(seeded, "SELECT COUNT(*) FROM demo_inventory") == 30
    assert scalar(seeded, "SELECT COUNT(*) FROM demo_inventory d JOIN products p USING (product_id) "
                          "WHERE p.verification_status <> 'verified'") == 0
    assert scalar(seeded, "SELECT COUNT(*) FROM demo_inventory WHERE NOT demo_only") == 0
    assert scalar(seeded, "SELECT MIN(stock_qty) FROM demo_inventory") == 0       # out-of-stock case exists


def test_demo_stock_for_a_candidate_is_rejected(seeded, tmp_path):
    shutil.copytree(DEMO_DIR, tmp_path / "demo")
    inv = tmp_path / "demo" / "demo_inventory.csv"
    inv.write_text(inv.read_text(encoding="utf-8") + "LAP-003,2,true\n", encoding="utf-8")
    with pytest.raises(CatalogValidationError, match="LAP-003"):
        import_demo_data(seeded, tmp_path / "demo")
    assert scalar(seeded, "SELECT COUNT(*) FROM demo_inventory") == 0


def test_invalid_demo_rows_are_rejected(seeded, tmp_path):
    shutil.copytree(DEMO_DIR, tmp_path / "demo")
    slots = tmp_path / "demo" / "repair_slots.csv"
    slots.write_text("starts_at,ends_at,status\n2026-12-05T10:00:00Z,2026-12-05T09:00:00Z,free\n", encoding="utf-8")
    with pytest.raises(CatalogValidationError, match="ends_at must be after"):
        import_demo_data(seeded, tmp_path / "demo")


def test_booked_slot_keeps_status_when_fixture_is_reimported(seeded):
    import_demo_data(seeded, DEMO_DIR)
    with seeded.begin() as conn:
        conn.execute(text("UPDATE repair_slots SET status = 'booked' WHERE slot_id = 1"))
    import_demo_data(seeded, DEMO_DIR)
    assert scalar(seeded, "SELECT status FROM repair_slots WHERE slot_id = 1") == "booked"


def test_demo_stock_is_visible_only_after_approval(seeded):
    import_demo_data(seeded, DEMO_DIR)
    assert scalar(seeded, "SELECT COUNT(*) FROM v_customer_demo_stock") == 0
    with seeded.begin() as conn:
        approve_product(conn, "LAP-001", "Ali")
    assert scalar(seeded, "SELECT COUNT(*) FROM v_customer_demo_stock") == 1


# ------------------------------------------------------------------ CLI
def test_cli_dry_run_needs_no_database(monkeypatch, capsys):
    monkeypatch.delenv("TECHCARE_DATABASE_URL", raising=False)
    assert seed_catalog.main(["--dry-run"]) == 0
    assert "Validated 40 rows" in capsys.readouterr().out


def test_cli_reports_validation_failure_with_exit_code_2(tmp_path, capsys):
    bad = tmp_path / "bad.csv"
    bad.write_text("product_id\nLAP-001\n", encoding="utf-8")
    assert seed_catalog.main(["--catalog", str(bad), "--dry-run"]) == 2
    assert "header mismatch" in capsys.readouterr().err


def test_cli_full_run_twice(db, monkeypatch, capsys):
    monkeypatch.setenv("TECHCARE_DATABASE_URL", db.url.render_as_string(hide_password=False))
    assert seed_catalog.main(["--init-schema", "--with-demo-data"]) == 0
    assert seed_catalog.main(["--with-demo-data"]) == 0
    assert "new=0" in capsys.readouterr().out
    assert scalar(db, "SELECT COUNT(*) FROM products") == 40


def test_review_cli_refuses_candidates_and_changes_nothing(seeded, monkeypatch, capsys):
    from scripts import review_products
    monkeypatch.setenv("TECHCARE_DATABASE_URL", seeded.url.render_as_string(hide_password=False))
    assert review_products.main(["approve", "LAP-001", "LAP-003", "--reviewer", "Ali"]) == 1   # LAP-003 is a candidate
    assert "only source-verified" in capsys.readouterr().err
    assert scalar(seeded, "SELECT COUNT(*) FROM products WHERE team_approved") == 0           # LAP-001 rolled back too
    assert review_products.main(["approve", "LAP-001", "--reviewer", "Ali"]) == 0
    assert scalar(seeded, "SELECT team_approved FROM products WHERE product_id = 'LAP-001'") == 1
    assert review_products.main(["revoke", "LAP-001"]) == 0
    assert scalar(seeded, "SELECT team_approved FROM products WHERE product_id = 'LAP-001'") == 0
