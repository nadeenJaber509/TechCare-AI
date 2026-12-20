"""Product tools on a real MySQL test database."""
from __future__ import annotations

from decimal import Decimal

import pytest


from backend.db.review import approve_demo_selling_price, approve_product
from backend.db.seed import import_catalog, import_demo_data
from backend.models.catalog import load_catalog_csv
from backend.tools.products import get_product, search_products
from tests.conftest import CATALOG, DEMO_DIR

APPROVED = ("LAP-001", "LAP-002", "PHN-001", "PHN-004", "ACC-001")


@pytest.fixture
def shop(db):
    import_catalog(db, load_catalog_csv(CATALOG))
    import_demo_data(db, DEMO_DIR)
    with db.begin() as conn:
        for product_id in APPROVED:
            approve_product(conn, product_id, "tester")
        for product_id in ("LAP-001", "LAP-002", "PHN-001", "PHN-004"):
            approve_demo_selling_price(conn, product_id, "tester")
    return db


def ids(products):
    return [p.product_id for p in products]


def test_get_product_returns_price_and_stock(shop):
    product = get_product(shop, "lap-001")
    assert (product.price, product.currency, product.stock_qty) == (Decimal("4950.00"), "ILS", 5)


def test_out_of_stock_is_zero_not_unknown(shop):
    assert get_product(shop, "LAP-002").stock_qty == 0


def test_in_stock_filter_excludes_zero_and_unknown(shop):
    found = search_products(shop, category="laptop", in_stock_only=True)
    assert found
    assert all(p.stock_qty is not None and p.stock_qty > 0 for p in found)
    assert "LAP-002" not in ids(found)


def test_unapproved_and_unknown_products_are_hidden(shop):
    assert get_product(shop, "PHN-002") is None
    assert get_product(shop, "NOPE-001") is None


def test_unconfirmed_currency_has_no_price(shop):
    product = get_product(shop, "ACC-001")
    assert product.price is None and product.currency is None


def test_demo_price_stays_hidden_until_explicitly_approved(db):
    import_catalog(db, load_catalog_csv(CATALOG))
    import_demo_data(db, DEMO_DIR)
    with db.begin() as conn:
        approve_product(conn, "LAP-001", "tester")
    assert get_product(db, "LAP-001").price is None
    with db.begin() as conn:
        approve_demo_selling_price(conn, "LAP-001", "tester")
    assert get_product(db, "LAP-001").price == Decimal("4950.00")


def test_no_internal_fields_are_returned(shop):
    fields = set(get_product(shop, "LAP-001").model_dump())
    assert not fields & {"usage_notes", "notes", "retailer_name", "listing_url", "reviewed_by"}


def test_search_finds_both_variants_cheapest_first(shop):
    assert ids(search_products(shop, "iPhone 15 pro")) == ["PHN-001", "PHN-004"]


def test_search_by_category_and_budget_uses_demo_selling_price(shop):
    assert ids(search_products(shop, category="laptop", max_price_ils=4000)) == ["LAP-002"]


def test_search_by_storage(shop):
    assert ids(search_products(shop, "iphone", min_storage_gb=256)) == ["PHN-004"]


@pytest.mark.parametrize("query", ["%", "_", "' OR 1=1 --"])
def test_special_characters_match_nothing(shop, query):
    assert search_products(shop, query) == []
