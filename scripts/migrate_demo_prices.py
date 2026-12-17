"""Preview/apply the additive demo selling-price migration for techcare_demo."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.engine import make_url

from backend.db.connection import database_url, get_engine, split_statements

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "backend/db/migrations/001_demo_selling_prices.sql"
TARGET_DATABASE = "techcare_demo"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="apply after reviewing the printed target")
    args = parser.parse_args(argv)
    load_dotenv(ROOT / ".env")
    try:
        url = database_url()
        database = make_url(url).database
    except (RuntimeError, ValueError) as error:
        print(f"MIGRATION REFUSED: {error}", file=sys.stderr)
        return 2
    if database != TARGET_DATABASE:
        print(f"MIGRATION REFUSED: configured database is not {TARGET_DATABASE!r}.", file=sys.stderr)
        return 2
    statements = split_statements(MIGRATION.read_text(encoding="utf-8"))
    print(f"Target database: {TARGET_DATABASE}")
    print(f"Migration statements: {len(statements)} (additive/idempotent; no DROP/TRUNCATE)")
    if not args.apply:
        print("Preview only. No database connection made; pass --apply to execute.")
        return 0
    engine = get_engine(url)
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
    print("Demo-price migration applied.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())