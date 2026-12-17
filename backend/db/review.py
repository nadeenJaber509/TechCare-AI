"""Human approval gate. Kept separate from import so research data is never auto-approved."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from sqlalchemy import Connection, text


class ApprovalError(ValueError):
    pass


class DemoPriceApprovalError(ValueError):
    pass


def approve_product(conn: Connection, product_id: str, reviewer: str) -> None:
    reviewer = (reviewer or "").strip()
    if not reviewer:
        raise ApprovalError("a named reviewer is required")
    status = conn.execute(
        text("SELECT verification_status FROM products WHERE product_id = :p"), {"p": product_id}
    ).scalar()
    if status is None:
        raise ApprovalError(f"unknown product {product_id}")
    if status != "verified":
        raise ApprovalError(f"{product_id} is '{status}'; only source-verified products can be approved")
    conn.execute(
        text("UPDATE products SET team_approved = TRUE, reviewed_by = :r WHERE product_id = :p"),
        {"r": reviewer, "p": product_id},
    )


def revoke_approval(conn: Connection, product_id: str) -> None:
    conn.execute(text("UPDATE products SET team_approved = FALSE WHERE product_id = :p"), {"p": product_id})


def approve_demo_selling_price(conn: Connection, product_id: str, reviewer: str,
                               selling_price_ils: Decimal | str | None = None) -> None:
    """Explicitly approve a proposal or a manually chosen ILS selling price."""
    reviewer = (reviewer or "").strip()
    if not reviewer:
        raise DemoPriceApprovalError("a named reviewer is required")
    product = conn.execute(text(
        "SELECT verification_status, team_approved FROM products WHERE product_id = :p"
    ), {"p": product_id}).first()
    if product is None:
        raise DemoPriceApprovalError(f"unknown product {product_id}")
    if product.verification_status != "verified" or not product.team_approved:
        raise DemoPriceApprovalError("product must be verified and team-approved first")
    proposal = conn.execute(text(
        "SELECT proposed_price_ils FROM product_demo_prices WHERE product_id = :p"
    ), {"p": product_id}).scalar()
    if selling_price_ils is None:
        selling_price_ils = proposal
    if selling_price_ils is None:
        raise DemoPriceApprovalError("no ILS proposal; provide an explicit selling price")
    try:
        price = Decimal(str(selling_price_ils))
    except InvalidOperation as error:
        raise DemoPriceApprovalError("selling price must be a positive ILS amount") from error
    if not price.is_finite() or price <= 0 or price.as_tuple().exponent < -2:
        raise DemoPriceApprovalError("selling price must be a positive ILS amount with at most 2 decimals")
    updated = conn.execute(text(
        "UPDATE product_demo_prices SET selling_price_ils = :price, status = 'approved', "
        "reviewed_by = :reviewer, reviewed_at = UTC_TIMESTAMP() WHERE product_id = :p"
    ), {"price": price, "reviewer": reviewer, "p": product_id}).rowcount
    if updated != 1:
        raise DemoPriceApprovalError(f"no demo-price record for {product_id}; seed the catalog first")
