"""Pydantic validation: catalog CSV rows and operating-data payloads (no database needed)."""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from backend.models.catalog import (
    CSV_COLUMNS, CatalogRow, CatalogValidationError, Currency, CurrencyStatus,
    VerificationStatus, load_catalog_csv, propose_demo_selling_price, validate_rows,
)
from backend.models.operations import (
    DemoInventoryIn, RepairRequestCreate, RepairServiceIn, RepairSlotIn, StaffTicketCreate,
)
from tests.conftest import CATALOG, VERIFIED

KEY = "abcdefgh12345678"


# ---------------------------------------------------------------- real data
def test_real_catalog_validates_with_expected_shape():
    rows = load_catalog_csv(CATALOG)
    assert len(rows) == 40
    assert Counter(r.category.value for r in rows) == {"laptop": 16, "smartphone": 10, "tablet": 6, "accessory": 8}
    assert Counter(r.verification_status.value for r in rows) == {"verified": 30, "candidate": 10}


def test_verified_file_is_the_verified_subset():
    all_rows = {r.product_id: r for r in load_catalog_csv(CATALOG) if r.verification_status is VerificationStatus.VERIFIED}
    assert {r.product_id: r for r in load_catalog_csv(VERIFIED)} == all_rows


def test_candidates_stay_visible_as_candidates():
    candidates = [r for r in load_catalog_csv(CATALOG) if r.verification_status is VerificationStatus.CANDIDATE]
    assert sorted(r.product_id for r in candidates) == [
        "LAP-003", "LAP-005", "LAP-006", "LAP-007", "LAP-008", "LAP-009", "LAP-010", "LAP-011", "LAP-012", "LAP-016"]


def test_cobra_ambiguous_currency_is_unconfirmed_and_currency_free():
    rows = {r.product_id: r for r in load_catalog_csv(CATALOG)}
    for pid in ("LAP-009", "TAB-003", "ACC-001"):
        assert rows[pid].currency_status is CurrencyStatus.UNCONFIRMED
        assert rows[pid].listed_currency is None
        assert rows[pid].listed_price is not None
        assert rows[pid].to_source().raw_price_display.endswith("$")


def test_missing_price_is_none_never_zero_and_status_mapped():
    rows = {r.product_id: r for r in load_catalog_csv(CATALOG)}
    for pid in ("LAP-007", "LAP-010", "LAP-012"):
        source = rows[pid].to_source()
        assert source.reference_price is None
        assert source.currency is None
        assert source.currency_status is CurrencyStatus.NOT_LISTED  # CSV 'not_applicable' -> DB 'not_listed'


def test_observed_on_uses_price_date_else_listing_check_date():
    rows = {r.product_id: r for r in load_catalog_csv(CATALOG)}
    priced, unpriced = rows["LAP-001"].to_source(), rows["LAP-007"].to_source()
    assert priced.observed_on == rows["LAP-001"].price_checked_on
    assert unpriced.observed_on == rows["LAP-007"].checked_on


def test_import_never_carries_approval():
    product = load_catalog_csv(CATALOG)[0].to_product()
    assert not hasattr(product, "team_approved")


# ---------------------------------------------------------------- bad rows
def _verified_laptop(raw):
    return raw["LAP-001"]  # verified, confirmed currency


def _assert_rejected(raw_row, fragment):
    with pytest.raises(ValidationError) as exc:
        CatalogRow.model_validate(raw_row)
    assert fragment in str(exc.value), str(exc.value)


@pytest.mark.parametrize("field,value,fragment", [
    ("category", "phone", "category"),
    ("product_id", "LAP-1", "product_id"),
    ("product_id", "PHN-001", "does not match category"),
    ("ram_gb", "0", "ram_gb"),
    ("ram_gb", "-8", "ram_gb"),
    ("storage_gb", "abc", "storage_gb"),
    ("listed_price", "0", "listed_price"),
    ("listed_price", "-5", "listed_price"),
    ("listed_price", "12.345", "listed_price"),
    ("listed_price", "cheap", "invalid price"),
    ("listed_currency", "EUR", "listed_currency"),
    ("listed_currency", "ils", "listed_currency"),
    ("currency_status", "maybe", "currency_status"),
    ("verification_status", "approved", "verification_status"),
    ("local_listing_url", "http://www.bluetech.ps/product/x", "https"),
    ("local_listing_url", "https://www.bluetech.ps/", "https"),
    ("local_listing_url", "https://shady-store.example/p/1", "not a documented retailer"),
    ("manufacturer_spec_url", "ftp://hp.com/x", "https"),
    ("checked_on", "2026-13-40", "checked_on"),
    ("checked_on", (date.today() + timedelta(days=2)).isoformat(), "future"),
    ("other_specs", "{not json", "not valid JSON"),
    ("other_specs", '["a"]', "other_specs"),
    ("other_specs", '{"dpi_max": 800}', "dpi_max"),          # accessory-only key on a laptop
    ("other_specs", '{"display_in": "big"}', "display_in"),
    ("usage_notes", "", "usage_notes"),
    ("brand", "", "brand"),
])
def test_invalid_field_rejected(raw, field, value, fragment):
    row = _verified_laptop(raw)
    row[field] = value
    _assert_rejected(row, fragment)


def test_confirmed_currency_requires_currency(raw):
    row = _verified_laptop(raw)
    row["listed_currency"] = ""
    _assert_rejected(row, "confirmed currency requires")


def test_unconfirmed_must_not_have_currency(raw):
    row = raw["TAB-003"]
    row["listed_currency"] = "USD"
    _assert_rejected(row, "must stay blank")


def test_unconfirmed_display_must_match_amount(raw):
    row = raw["TAB-003"]
    row["listed_price_display"] = "999.00 $"
    _assert_rejected(row, "same amount")


def test_unconfirmed_requires_raw_display(raw):
    row = raw["TAB-003"]
    row["listed_price_display"] = ""
    _assert_rejected(row, "listed_price_display")


def test_not_listed_cannot_carry_price(raw):
    row = raw["LAP-007"]
    row["listed_price"] = "100.00"
    _assert_rejected(row, "must not carry price fields")


def test_price_requires_observation_date(raw):
    row = _verified_laptop(raw)
    row["price_checked_on"] = ""
    _assert_rejected(row, "price_checked_on is required")


def test_verified_requires_price_and_manufacturer_url(raw):
    row = raw["LAP-007"]; row["verification_status"] = "verified"
    _assert_rejected(row, "verified product needs")
    row = _verified_laptop(raw); row["manufacturer_spec_url"] = ""
    _assert_rejected(row, "manufacturer_spec_url")


def test_candidate_without_manufacturer_url_is_allowed(raw):
    row = raw["LAP-006"]
    assert row["verification_status"] == "candidate" and row["manufacturer_spec_url"] == ""
    assert CatalogRow.model_validate(row).manufacturer_spec_url is None


def test_text_is_normalized(raw):
    row = _verified_laptop(raw)
    row["brand"], row["model"] = "  HP  ", "OmniBook   X\tFlip"
    parsed = CatalogRow.model_validate(row)
    assert (parsed.brand, parsed.model) == ("HP", "OmniBook X Flip")


def test_price_is_exact_decimal(raw):
    parsed = CatalogRow.model_validate(_verified_laptop(raw))
    assert isinstance(parsed.listed_price, Decimal)
    assert parsed.listed_currency in set(Currency)


def test_demo_price_proposal_uses_confirmed_ils_only():
    rows = {row.product_id: row for row in load_catalog_csv(CATALOG)}
    assert propose_demo_selling_price(rows["LAP-001"]) == Decimal("4950.00")
    assert propose_demo_selling_price(rows["ACC-001"]) is None
    assert propose_demo_selling_price(rows["LAP-007"]) is None
    usd = rows["LAP-001"].model_copy(update={"listed_currency": Currency.USD})
    assert propose_demo_selling_price(usd) is None


def test_specs_are_category_specific(raw):
    row = raw["ACC-001"]
    row["other_specs"] = '{"anc": true, "chip": "H2"}'
    assert CatalogRow.model_validate(row).other_specs == {"anc": True, "chip": "H2"}
    row["other_specs"] = '{"anc": "yes"}'
    _assert_rejected(row, "anc")


# ---------------------------------------------------------------- file level
def test_all_errors_reported_together(raw):
    a, b = raw["LAP-001"], raw["PHN-001"]
    a["ram_gb"], b["listed_price"] = "0", "-1"
    with pytest.raises(CatalogValidationError) as exc:
        validate_rows([a, b])
    assert len(exc.value.errors) == 2
    assert "LAP-001" in exc.value.errors[0] and "PHN-001" in exc.value.errors[1]


def test_duplicate_product_id_rejected(raw):
    with pytest.raises(CatalogValidationError, match="duplicate product_id"):
        validate_rows([raw["LAP-001"], dict(raw["LAP-001"])])


def test_duplicate_variant_rejected_case_insensitively(raw):
    clone = dict(raw["LAP-001"])
    clone.update(product_id="LAP-099", brand=clone["brand"].upper(), local_listing_url="https://www.bluetech.ps/other")
    with pytest.raises(CatalogValidationError, match=r"duplicate \(brand, model, variant\)"):
        validate_rows([raw["LAP-001"], clone])


def test_header_mismatch_rejected(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text(",".join(CSV_COLUMNS[:-1]) + ",surprise\n", encoding="utf-8")
    with pytest.raises(CatalogValidationError, match="header mismatch"):
        load_catalog_csv(bad)


# ---------------------------------------------------------------- operations
def test_demo_inventory_rules():
    assert DemoInventoryIn(product_id="LAP-001", stock_qty=0).demo_only is True
    with pytest.raises(ValidationError):
        DemoInventoryIn(product_id="LAP-001", stock_qty=-1)
    with pytest.raises(ValidationError):
        DemoInventoryIn(product_id="LAP-001", stock_qty=3, demo_only=False)


def test_repair_service_policy_id_format():
    assert RepairServiceIn(service_name="x", expected_duration_min=30, policy_source_id="TC-REP-01")
    for bad in ("tc-rep-01", "TC-REP-1", "REP-01"):
        with pytest.raises(ValidationError):
            RepairServiceIn(service_name="x", expected_duration_min=30, policy_source_id=bad)
    with pytest.raises(ValidationError):
        RepairServiceIn(service_name="x", expected_duration_min=0)


def test_repair_slot_requires_timezone_and_normalizes_to_utc():
    slot = RepairSlotIn(starts_at="2026-12-01T09:00:00+02:00", ends_at="2026-12-01T10:00:00+02:00")
    assert slot.starts_at.hour == 7 and slot.starts_at.tzinfo is None
    with pytest.raises(ValidationError, match="timezone"):
        RepairSlotIn(starts_at="2026-12-01T09:00:00", ends_at="2026-12-01T10:00:00")
    with pytest.raises(ValidationError, match="after"):
        RepairSlotIn(starts_at="2026-12-01T10:00:00Z", ends_at="2026-12-01T10:00:00Z")
    with pytest.raises(ValidationError, match="8 hours"):
        RepairSlotIn(starts_at="2026-12-01T00:00:00Z", ends_at="2026-12-01T09:00:00Z")


def test_repair_request_payload():
    base = dict(session_id="3f2b8c1e-0d4a-4b6e-9c1f-2a7d5e8b9c10", service_id=1, slot_id=1,
                issue_summary="Screen flickers", idempotency_key=KEY)
    assert RepairRequestCreate(**base, device_description="HP laptop")
    assert RepairRequestCreate(**base, product_id="LAP-001")
    with pytest.raises(ValidationError, match="product_id or device_description"):
        RepairRequestCreate(**base)
    for bad_key in ("short", "has spaces in the key!!", "x" * 101):
        with pytest.raises(ValidationError):
            RepairRequestCreate(**{**base, "idempotency_key": bad_key}, device_description="d")
    with pytest.raises(ValidationError):
        RepairRequestCreate(**{**base, "session_id": "not-a-uuid"}, device_description="d")


def test_staff_ticket_payload():
    assert StaffTicketCreate(session_id="3f2b8c1e-0d4a-4b6e-9c1f-2a7d5e8b9c10", reason="human requested", summary="s")
    with pytest.raises(ValidationError):
        StaffTicketCreate(session_id="3f2b8c1e-0d4a-4b6e-9c1f-2a7d5e8b9c10", reason="", summary="s")
