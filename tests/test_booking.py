"""Booking tool on real MySQL (skipped without TECHCARE_TEST_DATABASE_URL), plus slot times."""
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from sqlalchemy import text

from backend.models.operations import RepairRequestCreate
from backend.tools.booking import (create_repair_request, list_free_slots, new_idempotency_key,
                                   service_for)
from scripts.add_slots import add_slots, slot_times

NOW = datetime(2026, 12, 14, 12, 0)
TODAY = date(2026, 12, 14)   # a Monday


def test_no_slots_on_friday_and_hours_are_local():
    slots = slot_times(TODAY, days=7)
    assert len(slots) == 18                               # 6 open days x 3
    assert all(start.date() != date(2026, 12, 18) for start, _ in slots)
    assert slots[0][0] == datetime(2026, 12, 15, 8, 0)    # 10:00 in Hebron is 08:00 UTC


def prepare(db):
    with db.begin() as conn:
        conn.execute(text("INSERT INTO repair_services (service_name, category, expected_duration_min) "
                          "VALUES ('General', NULL, 30), ('Phone', 'smartphone', 45)"))
    add_slots(db, TODAY, days=2)
    return list_free_slots(db, now=NOW)


def request(db, slot_id, **changes):
    data = {"session_id": uuid.uuid4(), "service_id": service_for(db, "smartphone").service_id,
            "slot_id": slot_id, "device_description": "iPhone 13", "issue_summary": "Broken screen",
            "contact_reference": "Test User 0590000000", "idempotency_key": new_idempotency_key()}
    return RepairRequestCreate(**{**data, **changes})


def count(db):
    with db.connect() as conn:
        return conn.execute(text("SELECT COUNT(*) FROM repair_requests")).scalar_one()


def test_add_slots_twice_adds_nothing(db):
    assert add_slots(db, TODAY, days=2) == 6
    assert add_slots(db, TODAY, days=2) == 0


def test_service_follows_the_device(db):
    prepare(db)
    assert service_for(db, "smartphone").service_name == "Phone"
    assert service_for(db, "laptop").service_name == "General"


def test_booking_takes_the_slot(db):
    slot = prepare(db)[0]
    result = create_repair_request(db, request(db, slot.slot_id), now=NOW)
    assert result.ok and result.reference.startswith("TC-") and not result.already_saved
    assert slot.slot_id not in [s.slot_id for s in list_free_slots(db, now=NOW)]


def test_confirming_twice_saves_once(db):
    booking = request(db, prepare(db)[0].slot_id)
    first = create_repair_request(db, booking, now=NOW)
    second = create_repair_request(db, booking, now=NOW)
    assert second.ok and second.already_saved and second.reference == first.reference
    assert count(db) == 1


def test_double_click_at_the_same_moment(db):
    booking = request(db, prepare(db)[0].slot_id)
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: create_repair_request(db, booking, now=NOW), range(4)))
    assert all(r.ok for r in results) and len({r.reference for r in results}) == 1
    assert count(db) == 1


def test_two_customers_cannot_take_one_slot(db):
    slot_id = prepare(db)[0].slot_id
    bookings = [request(db, slot_id), request(db, slot_id)]
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda b: create_repair_request(db, b, now=NOW), bookings))
    assert sorted(r.ok for r in results) == [False, True]
    assert [r.error for r in results if not r.ok] == ["slot_unavailable"]
    assert count(db) == 1


def test_bad_requests_save_nothing(db):
    slots = prepare(db)
    past = create_repair_request(db, request(db, slots[0].slot_id), now=NOW + timedelta(days=30))
    missing = create_repair_request(db, request(db, 9999), now=NOW)
    service = create_repair_request(db, request(db, slots[0].slot_id, service_id=999), now=NOW)
    assert [past.error, missing.error, service.error] == ["slot_unavailable"] * 2 + ["unknown_service"]
    assert count(db) == 0


def test_key_cannot_move_to_another_slot(db):
    slots = prepare(db)
    booking = request(db, slots[0].slot_id)
    create_repair_request(db, booking, now=NOW)
    other = booking.model_copy(update={"slot_id": slots[1].slot_id})
    assert create_repair_request(db, other, now=NOW).error == "key_reused"
    assert count(db) == 1
