"""Human approval gate. Kept separate from import so research data is never auto-approved."""
from __future__ import annotations

from sqlalchemy import Connection, text


class ApprovalError(ValueError):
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
