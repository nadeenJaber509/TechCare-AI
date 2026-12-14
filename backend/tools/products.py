"""Read-only product tools. They see approved products only (the v_customer_* views).

The price is the TechCare demo price. It was first taken from public retailer listings.
Retailer names, links and team notes are never returned.
The caller sends English brand and model names, for example "iphone 15".
"""
from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from pydantic import BaseModel
from sqlalchemy import Engine, text


class Product(BaseModel):
    product_id: str
    display_name: str
    category: str
    brand: str
    cpu: str | None
    ram_gb: int | None
    storage_gb: int | None
    specs: dict[str, Any]
    price: Decimal | None      # None means "no price", never guess one
    currency: str | None
    stock_qty: int | None      # None means "unknown", 0 means "out of stock"


_PRODUCTS = (
    "SELECT p.product_id, p.display_name, p.category, p.brand, p.cpu, p.ram_gb, p.storage_gb,"
    " p.other_specs, s.stock_qty"
    " FROM v_customer_products p"
    " LEFT JOIN v_customer_demo_stock s ON s.product_id = p.product_id"
)
_PRICES = (
    "SELECT product_id, reference_price, currency FROM v_customer_price_observations"
    " ORDER BY observed_on, source_id"
)


def _like(word: str) -> str:
    """Make user text safe inside LIKE, so % and _ are normal characters."""
    for char in ("!", "%", "_"):
        word = word.replace(char, "!" + char)
    return f"%{word.lower()}%"


def _fetch(engine: Engine, where: list[str], params: dict[str, Any]) -> list[Product]:
    sql = _PRODUCTS + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY p.product_id"
    with engine.connect() as conn:
        rows = conn.execute(text(sql), params).mappings().all()
        # Rows are sorted oldest first, so the newest price wins.
        prices = {r.product_id: r for r in conn.execute(text(_PRICES))}
    products = []
    for row in rows:
        price = prices.get(row["product_id"])
        specs = row["other_specs"]
        products.append(Product(
            product_id=row["product_id"],
            display_name=row["display_name"],
            category=row["category"],
            brand=row["brand"],
            cpu=row["cpu"],
            ram_gb=row["ram_gb"],
            storage_gb=row["storage_gb"],
            specs=json.loads(specs) if isinstance(specs, str) else specs,
            price=Decimal(str(price.reference_price)) if price else None,
            currency=price.currency if price else None,
            stock_qty=row["stock_qty"],
        ))
    return products


def get_product(engine: Engine, product_id: str) -> Product | None:
    """One approved product by its ID, or None."""
    found = _fetch(engine, ["p.product_id = :pid"], {"pid": product_id.strip().upper()})
    return found[0] if found else None


def search_products(
    engine: Engine,
    query: str = "",
    *,
    category: str | None = None,
    brand: str | None = None,
    max_price_ils: float | None = None,
    min_ram_gb: int | None = None,
    min_storage_gb: int | None = None,
    limit: int = 5,
) -> list[Product]:
    """Approved products that match every given filter. Cheapest first."""
    where: list[str] = []
    params: dict[str, Any] = {}
    for index, word in enumerate(query.split()[:8]):
        where.append(
            f"LOWER(CONCAT_WS(' ', p.brand, p.model, p.variant, p.display_name)) LIKE :w{index} ESCAPE '!'"
        )
        params[f"w{index}"] = _like(word)
    if category:
        where.append("p.category = :category")
        params["category"] = category.lower()
    if brand:
        where.append("LOWER(p.brand) = :brand")
        params["brand"] = brand.strip().lower()
    if min_ram_gb is not None:
        where.append("p.ram_gb >= :ram")
        params["ram"] = min_ram_gb
    if min_storage_gb is not None:
        where.append("p.storage_gb >= :storage")
        params["storage"] = min_storage_gb

    products = _fetch(engine, where, params)
    if max_price_ils is not None:
        budget = Decimal(str(max_price_ils))
        products = [p for p in products if p.currency == "ILS" and p.price is not None and p.price <= budget]
    products.sort(key=lambda p: (p.price is None, p.price or 0, p.product_id))
    return products[: max(1, min(limit, 10))]
