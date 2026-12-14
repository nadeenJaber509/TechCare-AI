"""Try the product search by hand:  python -m scripts.try_tools iphone"""
from __future__ import annotations

import sys

from backend.db.connection import get_engine
from backend.tools.products import search_products


def main() -> None:
    found = search_products(get_engine(), " ".join(sys.argv[1:]))
    if not found:
        print("No approved product found.")
    for p in found:
        price = f"{p.price} {p.currency}" if p.price is not None else "no price"
        print(f"{p.product_id} | {p.display_name} | {price} | stock: {p.stock_qty}")


if __name__ == "__main__":
    main()
