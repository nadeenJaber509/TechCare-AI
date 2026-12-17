"""Repair booking: free slots, services and the single write.

The write is atomic and safe to repeat. The same idempotency key always gives the same booking,
so two clicks on "confirm" never create two rows. Times in the database are UTC.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from backend.models.operations import RepairRequestCreate


class Slot(BaseModel):
    slot_id: int
    starts_at: datetime   # UTC, no timezone attached
    ends_at: datetime


class Service(BaseModel):
    service_id: int
    service_name: str
    category: str | None
    expected_duration_min: int


class BookingResult(BaseModel):
    ok: bool
    reference: str | None = None
    already_saved: bool = False
    error: str | None = None   # slot_unavailable | unknown_service | key_reused | invalid


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_idempotency_key() -> str:
    """Make one when the summary is shown, and keep it until the customer confirms."""
    return uuid.uuid4().hex


def list_free_slots(engine: Engine, limit: int = 6, now: datetime | None = None) -> list[Slot]:
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT slot_id, starts_at, ends_at FROM repair_slots "
            "WHERE status = 'free' AND starts_at > :now ORDER BY starts_at LIMIT :limit"
        ), {"now": now or utc_now(), "limit": limit}).mappings().all()
    return [Slot(**row) for row in rows]


def service_for(engine: Engine, category: str | None) -> Service | None:
    """The active service of a device category, or the general one."""
    with engine.connect() as conn:
        row = conn.execute(text(
            "SELECT service_id, service_name, category, expected_duration_min FROM repair_services "
            "WHERE is_active AND (category = :category OR category IS NULL) "
            "ORDER BY category IS NULL, service_id LIMIT 1"
        ), {"category": category}).mappings().first()
    return Service(**row) if row else None


def _saved(conn, request: RepairRequestCreate) -> BookingResult | None:
    """The booking already stored under this key, if any."""
    row = conn.execute(text(
        "SELECT booking_reference, session_id, slot_id FROM repair_requests WHERE idempotency_key = :key"
    ), {"key": request.idempotency_key}).first()
    if row is None:
        return None
    if row.session_id != str(request.session_id) or row.slot_id != request.slot_id:
        return BookingResult(ok=False, error="key_reused")
    return BookingResult(ok=True, reference=row.booking_reference, already_saved=True)


def create_repair_request(engine: Engine, request: RepairRequestCreate,
                          now: datetime | None = None) -> BookingResult:
    """Call this only after the customer pressed confirm."""
    now = now or utc_now()
    try:
        with engine.begin() as conn:
            # Lock the slot first. A second click waits here, then sees the saved booking.
            slot = conn.execute(text(
                "SELECT status, starts_at FROM repair_slots WHERE slot_id = :id FOR UPDATE"
            ), {"id": request.slot_id}).first()
            saved = _saved(conn, request)
            if saved:
                return saved
            if slot is None or slot.status != "free" or slot.starts_at <= now:
                return BookingResult(ok=False, error="slot_unavailable")
            service = conn.execute(text(
                "SELECT 1 FROM repair_services WHERE service_id = :id AND is_active"
            ), {"id": request.service_id}).first()
            if service is None:
                return BookingResult(ok=False, error="unknown_service")

            conn.execute(text(
                "INSERT INTO sessions (session_id, created_at, expires_at) VALUES (:id, :now, :expires) "
                "ON DUPLICATE KEY UPDATE session_id = session_id"
            ), {"id": str(request.session_id), "now": now, "expires": now + timedelta(days=1)})
            reference = f"TC-{uuid.uuid4().hex[:8].upper()}"
            conn.execute(text(
                "INSERT INTO repair_requests (booking_reference, session_id, service_id, slot_id, "
                "product_id, device_description, issue_summary, contact_reference, idempotency_key) "
                "VALUES (:booking_reference, :session_id, :service_id, :slot_id, :product_id, "
                ":device_description, :issue_summary, :contact_reference, :idempotency_key)"
            ), {**request.model_dump(), "session_id": str(request.session_id),
                "booking_reference": reference})
            conn.execute(text("UPDATE repair_slots SET status = 'booked' WHERE slot_id = :id"),
                         {"id": request.slot_id})
        return BookingResult(ok=True, reference=reference)
    except IntegrityError:
        with engine.connect() as conn:
            return _saved(conn, request) or BookingResult(ok=False, error="invalid")
