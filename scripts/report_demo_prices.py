"""Generate a 40-product review report; proposals are not product or price approvals."""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

from backend.models.catalog import (CatalogRow, CurrencyStatus, VerificationStatus,
                                    load_catalog_csv, propose_demo_selling_price)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "docs/demo-price-review.csv"
CATALOG = ROOT / "data/catalog/products_candidates.csv"

_CANDIDATE_REASONS = {
    "LAP-003": "Candidate: regional display touch claim conflicts with available manufacturer evidence.",
    "LAP-005": "Candidate: exact-SKU manufacturer specifications were not accessible.",
    "LAP-006": "Candidate: HP product number is absent.",
    "LAP-007": "Candidate: retailer page unavailable; no confirmed listing price or HP product number.",
    "LAP-008": "Candidate: HP product number is absent.",
    "LAP-009": "Candidate: Lenovo MTM and exact CPU are unresolved.",
    "LAP-010": "Candidate: individual listing unavailable; price and HP product number are unconfirmed.",
    "LAP-011": "Candidate: HP product number is absent.",
    "LAP-012": "Candidate: exact configuration is unresolved and cached prices conflict.",
    "LAP-016": "Candidate: exact configuration is unestablished; Copilot+ claim is unconfirmed.",
}


def _reference_price(row: CatalogRow) -> str:
    if row.listed_price is None:
        return "Not listed"
    if row.currency_status is CurrencyStatus.UNCONFIRMED:
        return f"{row.listed_price_display} (currency unconfirmed)"
    return f"{row.listed_price:.2f} {row.listed_currency.value}"


def review_rows(rows: list[CatalogRow]) -> list[dict[str, str]]:
    report = []
    for row in rows:
        proposal = propose_demo_selling_price(row)
        reasons = []
        if row.verification_status is VerificationStatus.CANDIDATE:
            reasons.append(_CANDIDATE_REASONS[row.product_id])
            eligibility = "No: catalog candidate; resolve source-review issues first"
        else:
            eligibility = "Conditional: requires separate product approval and named price review"
            reasons.append("No team product approval or demo selling-price approval is granted by this report.")
        if proposal is None:
            if row.currency_status is CurrencyStatus.UNCONFIRMED:
                reasons.append("Reference currency is unconfirmed; amount was not interpreted as ILS.")
            elif row.listed_price is None:
                reasons.append("No retailer reference price; no demo price proposed.")
        report.append({
            "product_id": row.product_id,
            "product_name": row.display_name,
            "verification_status": row.verification_status.value,
            "reference_price_and_currency": _reference_price(row),
            "proposed_demo_selling_price_ils": (
                f"{proposal:.0f} ILS (pending review)" if proposal is not None else "Not proposed"
            ),
            "approval_eligibility": eligibility,
            "reasons_for_exclusion": " ".join(reasons),
        })
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=CATALOG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    rows = review_rows(load_catalog_csv(args.catalog))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    try:
        output_label = args.output.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        output_label = str(args.output)
    print(f"Wrote {len(rows)} review rows to {output_label}")
    print("Proposals are pending human review; no product or selling price was approved.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())