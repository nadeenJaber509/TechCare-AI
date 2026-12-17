"""Idempotent importers: validated catalog/demo data -> MySQL.

Re-running any importer never duplicates rows:
  * products          upsert on product_id (+ guard against (brand, model, variant) collisions)
  * product_sources   upsert on (product_id, retailer, listing URL, observed_on); a new
                      observation date adds history instead of overwriting
    * product_demo_prices one proposal/unavailable row per product; imports never approve a price
  * demo data         upsert on product_id / service_name / starts_at
Import NEVER sets team_approved or approves demo selling prices; human review is separate
(backend/db/review.py).
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import Connection, Engine, text

from backend.models.catalog import (CatalogRow, CatalogValidationError, VerificationStatus,
                                    propose_demo_selling_price)
from backend.models.operations import (DemoInventoryIn, DemoPriceStatus, DemoSellingPriceProposal,
                                      RepairServiceIn, RepairSlotIn)


@dataclass
class ImportReport:
    """Per table: rows processed and rows newly created.

    Newly created = table row-count delta. (SQLAlchemy's MySQL dialect sets FOUND_ROWS, so
    cursor.rowcount cannot tell an insert from an update here.)
    """

    processed: dict[str, int] = field(default_factory=dict)
    inserted: dict[str, int] = field(default_factory=dict)

    def merge(self, other: "ImportReport") -> None:
        self.processed.update(other.processed)
        self.inserted.update(other.inserted)

    def summary(self) -> str:
        return "\n".join(
            f"  {t:<17} processed={n:<3} new={self.inserted.get(t, 0):<3} "
            f"already_present={n - self.inserted.get(t, 0)}"
            for t, n in sorted(self.processed.items())
        )


def _count(conn: Connection, table: str) -> int:
    return conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one()  # table is a code constant


class _Tally:
    """Counts rows before/after a block of upserts for one table."""

    def __init__(self, conn: Connection, report: ImportReport, table: str):
        self.conn, self.report, self.table, self.n = conn, report, table, 0

    def __enter__(self) -> "_Tally":
        self.before = _count(self.conn, self.table)
        return self

    def __exit__(self, *exc) -> None:
        if exc[0] is None:
            self.report.processed[self.table] = self.n
            self.report.inserted[self.table] = _count(self.conn, self.table) - self.before


_UPSERT_PRODUCT = text("""
INSERT INTO products (product_id, model_group_id, category, brand, model, variant, display_name,
                      cpu, ram_gb, storage_gb, other_specs, verification_status, reviewed_by)
VALUES (:product_id, :model_group_id, :category, :brand, :model, :variant, :display_name,
        :cpu, :ram_gb, :storage_gb, :other_specs, :verification_status, :reviewed_by) AS new
ON DUPLICATE KEY UPDATE
  team_approved       = IF(new.verification_status = 'verified', products.team_approved, FALSE),
  model_group_id      = new.model_group_id,
  category            = new.category,
  brand               = new.brand,
  model               = new.model,
  variant             = new.variant,
  display_name        = new.display_name,
  cpu                 = new.cpu,
  ram_gb              = new.ram_gb,
  storage_gb          = new.storage_gb,
  other_specs         = new.other_specs,
  verification_status = new.verification_status,
  reviewed_by         = COALESCE(new.reviewed_by, products.reviewed_by)
""")

_UPSERT_SOURCE = text("""
INSERT INTO product_sources (product_id, retailer_name, listing_url, reference_price, currency,
                             raw_price_display, currency_status, observed_on, listing_checked_on,
                             manufacturer_spec_url, source_stock_label, notes)
VALUES (:product_id, :retailer_name, :listing_url, :reference_price, :currency,
        :raw_price_display, :currency_status, :observed_on, :listing_checked_on,
        :manufacturer_spec_url, :source_stock_label, :notes) AS new
ON DUPLICATE KEY UPDATE
  reference_price       = new.reference_price,
  currency              = new.currency,
  raw_price_display     = new.raw_price_display,
  currency_status       = new.currency_status,
  listing_checked_on    = new.listing_checked_on,
  manufacturer_spec_url = new.manufacturer_spec_url,
  source_stock_label    = new.source_stock_label,
  notes                 = new.notes
""")

_UPSERT_DEMO_PRICE = text("""
INSERT INTO product_demo_prices (product_id, proposed_price_ils, selling_price_ils, status,
                                                                 based_on_source_id, reviewed_by, reviewed_at)
VALUES (:product_id, :proposed_price_ils, NULL, :status, :based_on_source_id, NULL, NULL) AS new
ON DUPLICATE KEY UPDATE
    proposed_price_ils = IF(product_demo_prices.status IN ('pending', 'unavailable'),
                                                    new.proposed_price_ils, product_demo_prices.proposed_price_ils),
    status = IF(product_demo_prices.status IN ('pending', 'unavailable'),
                            new.status, product_demo_prices.status),
    based_on_source_id = IF(product_demo_prices.status IN ('pending', 'unavailable'),
                                                    new.based_on_source_id, product_demo_prices.based_on_source_id)
""")


def _product_params(row: CatalogRow) -> dict:
    p = row.to_product()
    return {
        **p.model_dump(mode="python", exclude={"other_specs"}),
        "category": p.category.value,
        "verification_status": p.verification_status.value,
        "other_specs": json.dumps(p.other_specs, ensure_ascii=False, sort_keys=True),
    }


def _source_params(row: CatalogRow) -> dict:
    s = row.to_source()
    return {
        **s.model_dump(mode="python"),
        "currency": s.currency.value if s.currency else None,
        "currency_status": s.currency_status.value,
    }


def _check_identity_collision(conn: Connection, row: CatalogRow) -> None:
    clash = conn.execute(
        text("SELECT product_id FROM products WHERE brand = :b AND model = :m AND variant = :v "
             "AND product_id <> :pid"),
        {"b": row.brand, "m": row.model, "v": row.variant, "pid": row.product_id},
    ).scalar()
    if clash:
        raise CatalogValidationError(
            [f"{row.product_id} has the same (brand, model, variant) as existing product {clash}"]
        )


def import_catalog(engine: Engine, rows: list[CatalogRow]) -> ImportReport:
    """Upsert validated rows in ONE transaction: all-or-nothing."""
    report = ImportReport()
    with engine.begin() as conn:
        with (_Tally(conn, report, "products") as prod,
              _Tally(conn, report, "product_sources") as src,
              _Tally(conn, report, "product_demo_prices") as demo_prices):
            for row in rows:
                _check_identity_collision(conn, row)
                conn.execute(_UPSERT_PRODUCT, _product_params(row))
                prod.n += 1
                conn.execute(_UPSERT_SOURCE, _source_params(row))
                src.n += 1
                source = row.to_source()
                source_id = conn.execute(text(
                    "SELECT source_id FROM product_sources WHERE product_id = :product_id "
                    "AND retailer_name = :retailer_name AND listing_url = :listing_url "
                    "AND observed_on = :observed_on"
                ), {
                    "product_id": source.product_id,
                    "retailer_name": source.retailer_name,
                    "listing_url": source.listing_url,
                    "observed_on": source.observed_on,
                }).scalar_one()
                proposed_price = propose_demo_selling_price(row)
                proposal = DemoSellingPriceProposal(
                    product_id=row.product_id,
                    proposed_price_ils=proposed_price,
                    based_on_source_id=source_id if proposed_price is not None else None,
                    status=(DemoPriceStatus.PENDING if proposed_price is not None
                            else DemoPriceStatus.UNAVAILABLE),
                )
                conn.execute(_UPSERT_DEMO_PRICE, {
                    **proposal.model_dump(mode="python", exclude={"status"}),
                    "status": proposal.status.value,
                })
                demo_prices.n += 1
    return report


def crosscheck_verified(all_rows: list[CatalogRow], verified_rows: list[CatalogRow]) -> None:
    """products_verified.csv must be exactly the verified subset of the research catalog."""
    expected = {r.product_id: r for r in all_rows if r.verification_status is VerificationStatus.VERIFIED}
    actual = {r.product_id: r for r in verified_rows}
    problems = []
    if set(expected) != set(actual):
        problems.append(
            f"verified export mismatch: only_in_catalog={sorted(set(expected) - set(actual))} "
            f"only_in_verified_csv={sorted(set(actual) - set(expected))}"
        )
    for pid in sorted(set(expected) & set(actual)):
        if expected[pid] != actual[pid]:
            problems.append(f"{pid}: differs between products_candidates.csv and products_verified.csv")
    if problems:
        raise CatalogValidationError(problems)


# ---------------------------------------------------------------------------
# Fictional demo data
# ---------------------------------------------------------------------------
def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return [{k: (v or "").strip() or None for k, v in r.items()} for r in csv.DictReader(stream)]


def _validated(model, rows: list[dict], name: str) -> list:
    out, errors = [], []
    for i, raw in enumerate(rows, start=2):
        try:
            out.append(model.model_validate(raw))
        except ValidationError as exc:
            errors += [f"{name} line {i}: {'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]
    if errors:
        raise CatalogValidationError(errors)
    return out


_UPSERT_INVENTORY = text(
    "INSERT INTO demo_inventory (product_id, stock_qty, demo_only) "
    "VALUES (:product_id, :stock_qty, TRUE) AS new "
    "ON DUPLICATE KEY UPDATE stock_qty = new.stock_qty"
)
_UPSERT_SERVICE = text(
    "INSERT INTO repair_services (service_name, category, expected_duration_min, is_active, policy_source_id) "
    "VALUES (:service_name, :category, :expected_duration_min, :is_active, :policy_source_id) AS new "
    "ON DUPLICATE KEY UPDATE category = new.category, expected_duration_min = new.expected_duration_min, "
    "is_active = new.is_active, policy_source_id = new.policy_source_id"
)
# A slot already booked keeps its status when the fixture is re-imported.
_UPSERT_SLOT = text(
    "INSERT INTO repair_slots (starts_at, ends_at, status) VALUES (:starts_at, :ends_at, :status) AS new "
    "ON DUPLICATE KEY UPDATE ends_at = new.ends_at, "
    "status = IF(repair_slots.status = 'booked', repair_slots.status, new.status)"
)


def import_demo_data(engine: Engine, demo_dir: Path) -> ImportReport:
    """Seed FICTIONAL demo stock, repair services and slots from data/demo/*.csv."""
    inventory = _validated(DemoInventoryIn, _read_csv(demo_dir / "demo_inventory.csv"), "demo_inventory.csv")
    services = _validated(RepairServiceIn, _read_csv(demo_dir / "repair_services.csv"), "repair_services.csv")
    slots = _validated(RepairSlotIn, _read_csv(demo_dir / "repair_slots.csv"), "repair_slots.csv")
    report = ImportReport()
    with engine.begin() as conn:
        status = dict(conn.execute(text("SELECT product_id, verification_status FROM products")).all())
        bad = [i.product_id for i in inventory if status.get(i.product_id) != "verified"]
        if bad:
            raise CatalogValidationError(
                [f"demo stock only for source-verified products; not allowed/unknown: {bad}"]
            )
        with _Tally(conn, report, "demo_inventory") as tally:
            for item in inventory:
                conn.execute(_UPSERT_INVENTORY, item.model_dump(include={"product_id", "stock_qty"}))
                tally.n += 1
        with _Tally(conn, report, "repair_services") as tally:
            for svc in services:
                conn.execute(
                    _UPSERT_SERVICE,
                    {**svc.model_dump(), "category": svc.category.value if svc.category else None},
                )
                tally.n += 1
        with _Tally(conn, report, "repair_slots") as tally:
            for slot in slots:
                conn.execute(_UPSERT_SLOT, {**slot.model_dump(), "status": slot.status.value})
                tally.n += 1
    return report
