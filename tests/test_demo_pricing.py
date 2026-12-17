"""Offline demo-selling-price proposal, report, and migration safety checks."""
from __future__ import annotations

import csv
from decimal import Decimal

from backend.db.connection import split_statements
from backend.models.catalog import load_catalog_csv, propose_demo_selling_price
from backend.models.operations import DemoPriceStatus, DemoSellingPriceProposal
from scripts import migrate_demo_prices, report_demo_prices


def test_review_report_covers_all_products_and_excludes_uncertain_prices():
    catalog = load_catalog_csv(report_demo_prices.CATALOG)
    rows = report_demo_prices.review_rows(catalog)
    assert len(rows) == 40
    assert sum(row["proposed_demo_selling_price_ils"] != "Not proposed" for row in rows) == 34
    by_id = {row["product_id"]: row for row in rows}
    assert by_id["LAP-001"]["proposed_demo_selling_price_ils"] == "4950 ILS (pending review)"
    assert "candidate" in by_id["LAP-003"]["approval_eligibility"]
    assert by_id["ACC-001"]["reference_price_and_currency"] == "300.00 $ (currency unconfirmed)"
    assert by_id["ACC-001"]["proposed_demo_selling_price_ils"] == "Not proposed"
    assert "not interpreted as ILS" in by_id["ACC-001"]["reasons_for_exclusion"]


def test_proposals_are_pending_only_and_unavailable_has_no_price():
    proposal = DemoSellingPriceProposal(
        product_id="LAP-001", proposed_price_ils=Decimal("4950.00"),
        based_on_source_id=1, status=DemoPriceStatus.PENDING,
    )
    assert proposal.status is DemoPriceStatus.PENDING
    unavailable = DemoSellingPriceProposal(product_id="LAP-007", status=DemoPriceStatus.UNAVAILABLE)
    assert unavailable.proposed_price_ils is None


def test_migration_is_additive_and_default_cli_does_not_connect(monkeypatch, capsys):
    statements = split_statements(migrate_demo_prices.MIGRATION.read_text(encoding="utf-8"))
    assert len(statements) == 3
    assert all("DROP " not in statement.upper() and "TRUNCATE" not in statement.upper()
               for statement in statements)
    monkeypatch.setattr(migrate_demo_prices, "load_dotenv", lambda *_: None)
    monkeypatch.setattr(migrate_demo_prices, "database_url",
                        lambda: "mysql+pymysql://user:pass@localhost/techcare_demo")
    monkeypatch.setattr(migrate_demo_prices, "get_engine",
                        lambda *_: (_ for _ in ()).throw(AssertionError("preview must not connect")))
    assert migrate_demo_prices.main([]) == 0
    assert "Preview only" in capsys.readouterr().out


def test_report_cli_writes_all_40_rows_without_approving(tmp_path, capsys):
    output = tmp_path / "review.csv"
    assert report_demo_prices.main(["--output", str(output)]) == 0
    with output.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 40
    assert all("pending review" in row["proposed_demo_selling_price_ils"]
               or row["proposed_demo_selling_price_ils"] == "Not proposed" for row in rows)
    assert "no product or selling price was approved" in capsys.readouterr().out