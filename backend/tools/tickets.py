"""Confirmed support ticket write. Call only after the customer reviews the form."""
from __future__ import annotations

import re
from datetime import timedelta

from pydantic import BaseModel
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from backend.models.operations import StaffTicketCreate, SupportTicketForm
from backend.tools.booking import utc_now


class TicketResult(BaseModel):
    ok: bool
    reference: str | None = None
    already_saved: bool = False
    error: str | None = None


def ticket_reference(ticket_id: int) -> str:
    return f"TC-T-{ticket_id:08d}"


def _saved(conn, session_id: str, key: str) -> TicketResult | None:
    row = conn.execute(text(
        "SELECT ticket_id, session_id FROM staff_tickets WHERE idempotency_key = :key"
    ), {"key": key}).first()
    if row is None:
        return None
    if row.session_id != session_id:
        return TicketResult(ok=False, error="key_reused")
    return TicketResult(ok=True, reference=ticket_reference(row.ticket_id), already_saved=True)


def create_support_ticket(engine: Engine, ticket: StaffTicketCreate,
                          key: str) -> TicketResult:
    """One transaction, keyed by a token generated when the review screen opens."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,100}", key):
        return TicketResult(ok=False, error="invalid")
    session_id = str(ticket.session_id)
    now = utc_now()
    try:
        with engine.begin() as conn:
            # The session row serializes same-session submits, including concurrent clicks.
            conn.execute(text(
                "INSERT INTO sessions (session_id, created_at, expires_at) "
                "VALUES (:id, :now, :expires) ON DUPLICATE KEY UPDATE session_id = session_id"
            ), {"id": session_id, "now": now, "expires": now + timedelta(days=1)})
            saved = _saved(conn, session_id, key)
            if saved:
                return saved
            result = conn.execute(text(
                "INSERT INTO staff_tickets (session_id, reason, summary, idempotency_key) "
                "VALUES (:session_id, :reason, :summary, :key)"
            ), {"session_id": session_id, "reason": ticket.reason,
                "summary": ticket.summary, "key": key})
            reference = ticket_reference(result.lastrowid)
        return TicketResult(ok=True, reference=reference)
    except SQLAlchemyError:
        return TicketResult(ok=False, error="database_unavailable")


def ticket_from_form(session_id, form: SupportTicketForm) -> StaffTicketCreate:
    lines = [f"Customer: {form.name}", f"Contact: {form.contact}"]
    if form.device_or_order:
        lines.append(f"Device/order: {form.device_or_order}")
    lines.append(f"Issue: {form.issue}")
    return StaffTicketCreate(session_id=session_id, reason="human requested",
                             summary="\n".join(lines))
