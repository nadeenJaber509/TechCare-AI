"""Staff side of the store: read bookings and tickets, change their status.

Customer text is stored as typed. These functions return it as plain strings.
The staff page must show it as text, never as HTML.
Times in the database are UTC. `local_time` turns them into store time.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import Engine, text

LOCAL = ZoneInfo("Asia/Hebron")

BOOKING_STATUSES = ("confirmed", "cancelled", "completed")
TICKET_STATUSES = ("open", "in_progress", "resolved")
# A booking only moves forward. Cancelled and completed are final.
BOOKING_MOVES = {"confirmed": ("cancelled", "completed")}


class StaffResult(BaseModel):
    ok: bool
    error: str | None = None   # not_found | invalid_status | invalid_transition


class BookingRow(BaseModel):
    request_id: int
    reference: str
    status: str
    created_at: datetime        # UTC
    starts_at: datetime         # UTC
    service_name: str
    device: str | None
    issue: str
    contact: str | None


class TicketRow(BaseModel):
    ticket_id: int
    status: str
    created_at: datetime        # UTC
    updated_at: datetime        # UTC
    reason: str
    summary: str


def local_time(value: datetime) -> str:
    """UTC naive datetime from the database -> 'Sat 26/12 10:00' in store time."""
    return value.replace(tzinfo=timezone.utc).astimezone(LOCAL).strftime("%a %d/%m %H:%M")


_EMAIL = re.compile(r"([\w.+-])[\w.+-]*@([\w-]+(?:\.[\w-]+)+)")
_PHONE = re.compile(r"\+?\d[\d\s-]{5,}\d")


def mask_contact(value: str | None) -> str:
    """Hide the middle of phone numbers and the start of e-mail addresses. Names stay."""
    if not value:
        return ""

    def phone(match: re.Match) -> str:
        digits = sum(ch.isdigit() for ch in match.group(0))
        seen, out = 0, []
        for ch in match.group(0):
            if ch.isdigit():
                out.append(ch if seen < 3 or seen >= digits - 2 else "*")
                seen += 1
            else:
                out.append(ch)
        return "".join(out)

    masked = _EMAIL.sub(lambda m: f"{m.group(1)}***@{m.group(2)}", value)
    return _PHONE.sub(phone, masked)


def split_contact(value: str | None) -> tuple[str, str]:
    """'Sameh | 0599123456' -> ('Sameh', '0599123456').

    The number is shown in its own box. Mixed in one box with an Arabic name, the digits
    can display in the wrong order. No number found: the whole text is the name.
    """
    if not value:
        return "", ""
    match = _PHONE.search(value)
    if match is None:
        return value.strip(), ""
    name = (value[:match.start()] + " " + value[match.end():]).strip(" |-,:")
    return name, match.group(0)


def customer_name(summary: str) -> str:
    """The 'Customer:' line that the ticket form writes. Empty if the ticket has none."""
    for line in summary.splitlines():
        if line.startswith("Customer:"):
            return line.removeprefix("Customer:").strip()
    return ""


# ---------------------------------------------------------------- bookings

_BOOKING_SELECT = (
    "SELECT r.request_id, r.booking_reference AS reference, r.status, r.created_at, s.starts_at, "
    "v.service_name, r.device_description AS device, r.issue_summary AS issue, "
    "r.contact_reference AS contact "
    "FROM repair_requests r "
    "JOIN repair_slots s ON s.slot_id = r.slot_id "
    "JOIN repair_services v ON v.service_id = r.service_id "
)


def list_bookings(engine: Engine, status: str | None = None, limit: int = 200) -> list[BookingRow]:
    """Newest first. Pass a status to filter."""
    if status is not None and status not in BOOKING_STATUSES:
        return []
    where = "WHERE r.status = :status " if status else ""
    with engine.connect() as conn:
        rows = conn.execute(text(_BOOKING_SELECT + where + "ORDER BY r.created_at DESC, r.request_id DESC LIMIT :n"),
                            {"status": status, "n": limit}).mappings().all()
    return [BookingRow(**row) for row in rows]


def get_booking(engine: Engine, request_id: int) -> BookingRow | None:
    with engine.connect() as conn:
        row = conn.execute(text(_BOOKING_SELECT + "WHERE r.request_id = :id"),
                           {"id": request_id}).mappings().first()
    return BookingRow(**row) if row else None


def set_booking_status(engine: Engine, request_id: int, new_status: str) -> StaffResult:
    """Cancel or complete a booking. Cancelling also frees the slot, in the same transaction.

    The slot is locked first, like the booking write does, so the two cannot deadlock.
    """
    if new_status not in BOOKING_STATUSES:
        return StaffResult(ok=False, error="invalid_status")
    with engine.begin() as conn:
        first = conn.execute(text("SELECT slot_id FROM repair_requests WHERE request_id = :id"),
                             {"id": request_id}).first()
        if first is None:
            return StaffResult(ok=False, error="not_found")
        conn.execute(text("SELECT status FROM repair_slots WHERE slot_id = :id FOR UPDATE"),
                     {"id": first.slot_id})
        row = conn.execute(text("SELECT status FROM repair_requests WHERE request_id = :id FOR UPDATE"),
                           {"id": request_id}).first()
        if new_status not in BOOKING_MOVES.get(row.status, ()):
            return StaffResult(ok=False, error="invalid_transition")
        conn.execute(text("UPDATE repair_requests SET status = :status WHERE request_id = :id"),
                     {"status": new_status, "id": request_id})
        if new_status == "cancelled":
            conn.execute(text("UPDATE repair_slots SET status = 'free' "
                              "WHERE slot_id = :id AND status = 'booked'"), {"id": first.slot_id})
    return StaffResult(ok=True)


# ----------------------------------------------------------------- tickets

_TICKET_SELECT = "SELECT ticket_id, status, created_at, updated_at, reason, summary FROM staff_tickets "


def list_tickets(engine: Engine, status: str | None = None, limit: int = 200) -> list[TicketRow]:
    """Newest first. Pass a status to filter."""
    if status is not None and status not in TICKET_STATUSES:
        return []
    where = "WHERE status = :status " if status else ""
    with engine.connect() as conn:
        rows = conn.execute(text(_TICKET_SELECT + where + "ORDER BY created_at DESC, ticket_id DESC LIMIT :n"),
                            {"status": status, "n": limit}).mappings().all()
    return [TicketRow(**row) for row in rows]


def get_ticket(engine: Engine, ticket_id: int) -> TicketRow | None:
    with engine.connect() as conn:
        row = conn.execute(text(_TICKET_SELECT + "WHERE ticket_id = :id"), {"id": ticket_id}).mappings().first()
    return TicketRow(**row) if row else None


def set_ticket_status(engine: Engine, ticket_id: int, new_status: str) -> StaffResult:
    """Any of the three statuses is allowed. Staff may reopen a ticket."""
    if new_status not in TICKET_STATUSES:
        return StaffResult(ok=False, error="invalid_status")
    with engine.begin() as conn:
        exists = conn.execute(text("SELECT 1 FROM staff_tickets WHERE ticket_id = :id FOR UPDATE"),
                              {"id": ticket_id}).first()
        if exists is None:
            return StaffResult(ok=False, error="not_found")
        conn.execute(text("UPDATE staff_tickets SET status = :status WHERE ticket_id = :id"),
                     {"status": new_status, "id": ticket_id})
    return StaffResult(ok=True)
