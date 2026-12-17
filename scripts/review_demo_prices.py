"""Approve an independently reviewed TechCare demo selling price in ILS."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

from backend.db.connection import get_engine
from backend.db.review import DemoPriceApprovalError, approve_demo_selling_price

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product_id")
    parser.add_argument("--reviewer", required=True)
    parser.add_argument("--price-ils", help="optional independently chosen selling price")
    args = parser.parse_args(argv)
    load_dotenv(ROOT / ".env")
    try:
        with get_engine().begin() as connection:
            approve_demo_selling_price(connection, args.product_id, args.reviewer, args.price_ils)
    except DemoPriceApprovalError as error:
        print(f"PRICE APPROVAL REFUSED: {error}", file=sys.stderr)
        return 1
    print(f"Approved demo selling price for {args.product_id}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())