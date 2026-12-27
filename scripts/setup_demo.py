"""One-command demo setup for TechCare AI (FICTIONAL store data).

    python -m scripts.setup_demo

What it does, in order:
  1. waits for MySQL (TECHCARE_DATABASE_URL, from .env or the shell)
  2. creates the schema and imports the catalog and the fictional demo data
  3. adds future repair slots (safe to run again)
  4. replays the approvals recorded in data/demo/approvals.csv

Step 4 replays decisions that named people made earlier. It does not make new decisions.
A row is refused if the database no longer matches it. Nothing is approved in that case.
Safe to run again.
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import OperationalError

from backend.db.connection import get_engine
from backend.db.review import (ApprovalError, DemoPriceApprovalError,
                               approve_demo_selling_price, approve_product)
from scripts import add_slots, seed_catalog

ROOT = Path(__file__).resolve().parents[1]
APPROVALS_CSV = ROOT / "data/demo/approvals.csv"
COLUMNS = ["product_id", "source_price_ils", "price_ils", "reviewer", "approved_on"]


class ReplayError(ValueError):
    """The approvals file is invalid, or the database no longer matches it."""


@dataclass(frozen=True)
class Approval:
    product_id: str
    source_price_ils: Decimal | None   # the reference price the team saw. None: no ILS source, price set by hand.
    price_ils: Decimal                 # the demo selling price the team approved
    reviewer: str
    approved_on: str


def _money(value: str, where: str, field: str) -> Decimal:
    try:
        number = Decimal(value.strip())
    except InvalidOperation as error:
        raise ReplayError(f"{where}: {field} is not a number") from error
    if not number.is_finite() or number <= 0 or number.as_tuple().exponent < -2:
        raise ReplayError(f"{where}: {field} must be positive with at most 2 decimals")
    return number


def load_approvals(path: Path = APPROVALS_CSV) -> list[Approval]:
    """Read and validate the approvals file. No database needed."""
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != COLUMNS:
            raise ReplayError(f"{path.name}: columns must be exactly {COLUMNS}, got {reader.fieldnames}")
        rows, seen = [], set()
        for line_no, raw in enumerate(reader, start=2):
            where = f"{path.name} line {line_no}"
            product_id = (raw["product_id"] or "").strip()
            reviewer = (raw["reviewer"] or "").strip()
            if not product_id or not reviewer:
                raise ReplayError(f"{where}: product_id and reviewer are required")
            if product_id in seen:
                raise ReplayError(f"{where}: duplicate product {product_id}")
            seen.add(product_id)
            source_text = (raw["source_price_ils"] or "").strip()
            source = _money(source_text, where, "source_price_ils") if source_text else None
            price = _money(raw["price_ils"] or "", where, "price_ils")
            rows.append(Approval(product_id, source, price, reviewer, (raw["approved_on"] or "").strip()))
    if not rows:
        raise ReplayError(f"{path.name}: no rows")
    return rows


def replay_approvals(conn: Connection, approvals: list[Approval]) -> tuple[int, int]:
    """Apply the approvals. Returns (newly approved, already approved with the same price)."""
    changed = unchanged = 0
    for item in approvals:
        state = conn.execute(text(
            "SELECT d.status, d.proposed_price_ils, d.selling_price_ils "
            "FROM products p LEFT JOIN product_demo_prices d ON d.product_id = p.product_id "
            "WHERE p.product_id = :p"), {"p": item.product_id}).first()
        if state is None:
            raise ReplayError(f"{item.product_id}: product is not in the database")
        if state.status is None:
            raise ReplayError(f"{item.product_id}: no demo-price record (was the catalog imported?)")
        if state.status == "approved":
            if state.selling_price_ils == item.price_ils:
                unchanged += 1
                continue
            raise ReplayError(f"{item.product_id}: already approved at {state.selling_price_ils}, "
                              f"the file says {item.price_ils}. Resolve it by hand.")
        # The source price must be the one the team saw. If the catalog changed, the approval is stale.
        if state.proposed_price_ils != item.source_price_ils:
            raise ReplayError(f"{item.product_id}: the file says the source price is {item.source_price_ils}, "
                              f"but the database has {state.proposed_price_ils}. "
                              "The source data changed. Review the price again.")
        try:
            approve_product(conn, item.product_id, item.reviewer)
            approve_demo_selling_price(conn, item.product_id, item.reviewer, item.price_ils)
        except (ApprovalError, DemoPriceApprovalError) as error:
            raise ReplayError(f"{item.product_id}: {error}") from error
        changed += 1
    return changed, unchanged


def wait_for_database(seconds: int) -> Engine:
    """Connect to MySQL. A fresh container needs some seconds before it accepts logins."""
    deadline = time.monotonic() + seconds
    while True:
        engine = get_engine()
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return engine
        except OperationalError as error:
            engine.dispose()
            if time.monotonic() >= deadline:
                raise SystemExit(f"Cannot reach MySQL after {seconds} s: {error.orig}")
            print("Waiting for MySQL ...")
            time.sleep(3)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--wait", type=int, default=60, help="seconds to wait for MySQL (default 60)")
    parser.add_argument("--dry-run", action="store_true", help="validate approvals.csv only; no database")
    args = parser.parse_args(argv)

    try:
        approvals = load_approvals()
    except ReplayError as error:
        print(f"APPROVALS FILE REJECTED\n{error}", file=sys.stderr)
        return 2
    print(f"approvals.csv is valid: {len(approvals)} rows.")
    if args.dry_run:
        print("Dry run: nothing written.")
        return 0

    load_dotenv(ROOT / ".env")
    engine = wait_for_database(args.wait)

    print("\n[1/3] Schema, catalog and fictional demo data")
    code = seed_catalog.main(["--init-schema", "--with-demo-data"])
    if code != 0:
        return code

    print("\n[2/3] Future repair slots")
    add_slots.main()

    print("\n[3/3] Replay approvals from approvals.csv")
    try:
        with engine.begin() as conn:
            changed, unchanged = replay_approvals(conn, approvals)
    except ReplayError as error:
        print(f"REPLAY REFUSED (rolled back, nothing approved)\n{error}", file=sys.stderr)
        return 4
    print(f"Approved now: {changed}. Already approved with the same price: {unchanged}.")

    with engine.connect() as conn:
        visible = conn.execute(text("SELECT COUNT(*) FROM v_customer_demo_selling_prices")).scalar_one()
    print(f"\nProducts the customer chat can price: {visible} (approvals.csv has {len(approvals)}).")
    if visible != len(approvals):
        print("WARNING: the numbers differ. Check the catalog and the approvals file.", file=sys.stderr)
        return 5
    print("These are FICTIONAL demo prices. The approvals replay past decisions by named reviewers.")
    print("Next: streamlit run chat_app.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
