"""Human approval step: python -m scripts.review_products approve LAP-001 --reviewer "Name"."""
from __future__ import annotations

import argparse
import sys

from backend.db.connection import get_engine
from backend.db.review import ApprovalError, approve_product, revoke_approval


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("approve", "revoke"))
    ap.add_argument("product_ids", nargs="+")
    ap.add_argument("--reviewer", default="")
    args = ap.parse_args(argv)
    try:
        with get_engine().begin() as conn:  # all-or-nothing across the listed products
            for pid in args.product_ids:
                if args.action == "approve":
                    approve_product(conn, pid, args.reviewer)
                else:
                    revoke_approval(conn, pid)
                print(f"{args.action}d {pid}")
    except ApprovalError as exc:
        print(f"REFUSED (nothing changed): {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
