"""Seed MySQL from the research CSVs (idempotent).

Usage (from the repository root):
  export TECHCARE_DATABASE_URL='mysql+pymysql://USER:PASSWORD@HOST:3306/techcare?charset=utf8mb4'
  python -m scripts.seed_catalog --init-schema            # catalog only
  python -m scripts.seed_catalog --init-schema --with-demo-data
  python -m scripts.seed_catalog --dry-run                # validate CSVs, no database needed
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from backend.db.connection import get_engine, init_schema
from backend.db.seed import crosscheck_verified, import_catalog, import_demo_data
from backend.models.catalog import CatalogValidationError, load_catalog_csv

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", type=Path, default=ROOT / "data/catalog/products_candidates.csv")
    ap.add_argument("--verified", type=Path, default=ROOT / "data/catalog/products_verified.csv")
    ap.add_argument("--demo-dir", type=Path, default=ROOT / "data/demo")
    ap.add_argument("--init-schema", action="store_true", help="create tables/views if missing")
    ap.add_argument("--with-demo-data", action="store_true", help="also seed FICTIONAL demo stock/services/slots")
    ap.add_argument("--dry-run", action="store_true", help="validate only; do not touch the database")
    args = ap.parse_args(argv)

    try:
        rows = load_catalog_csv(args.catalog)
        crosscheck_verified(rows, load_catalog_csv(args.verified))
    except CatalogValidationError as exc:
        print(f"VALIDATION FAILED\n{exc}", file=sys.stderr)
        return 2
    status = Counter(r.verification_status.value for r in rows)
    print(f"Validated {len(rows)} rows from {args.catalog.name}: {dict(status)}")
    if args.dry_run:
        print("Dry run: nothing written.")
        return 0

    engine = get_engine()
    if args.init_schema:
        print(f"Schema ready ({init_schema(engine)} statements).")
    try:
        report = import_catalog(engine, rows)
        if args.with_demo_data:
            report.merge(import_demo_data(engine, args.demo_dir))
    except CatalogValidationError as exc:
        print(f"IMPORT REJECTED (rolled back)\n{exc}", file=sys.stderr)
        return 3
    print("Import complete:\n" + report.summary())
    print("Note: new products start with team_approved = FALSE. Products that are already verified keep "
          "their approval. Demo selling prices are approved separately.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
