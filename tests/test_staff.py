"""Staff tools on real MySQL (skipped without TECHCARE_TEST_DATABASE_URL), plus masking."""
from __future__ import annotations

import uuid
from datetime import date, datetime

import pytest
from sqlalchemy import text

from backend.models.operations import RepairRequestCreate, StaffTicketCreate
from backend.tools.booking import (create_repair_request, list_free_slots, new_idempotency_key,
                                   service_for)
from backend.tools.staff import (customer_name, get_booking, get_ticket, list_bookings, list_tickets,
                                 local_time, mask_contact, set_booking_status, set_ticket_status,
                                 split_contact)
from backend.tools.tickets import create_support_ticket
from scripts.add_slots import add_slots

NOW = datetime(2026, 12, 14, 12, 0)
TODAY = date(2026, 12, 14)


def test_mask_phone_keeps_name_and_edges():
    assert mask_contact("Sameh | 0599123456") == "Sameh | 059*****56"
    assert mask_contact("+970 59 912 3456") == "+970 ** *** **56"


def test_mask_email():
    assert mask_contact("Lina | lina.k@example.com") == "Lina | l***@example.com"


def test_mask_empty_and_short_numbers():
    assert mask_contact(None) == ""
    assert mask_contact("") == ""
    assert mask_contact("room 12") == "room 12"


@pytest.mark.parametrize("value, expected", [
    ("Sameh | 0599123456", ("Sameh", "0599123456")),
    ("سامح | 123333333", ("سامح", "123333333")),
    ("0599123456 | Lina", ("Lina", "0599123456")),
    ("+970 59 912 3456", ("", "+970 59 912 3456")),
    ("Lina only", ("Lina only", "")),
    ("", ("", "")),
    (None, ("", "")),
])
def test_split_contact(value, expected):
    assert split_contact(value) == expected


def test_arabic_name_and_masked_phone_stay_in_separate_cells():
    name, phone = split_contact("سامح | 123333333")
    assert mask_contact(phone) == "123****33"
    assert mask_contact(name) == "سامح"


def test_customer_name_from_ticket_summary():
    assert customer_name("Customer: Nour\nContact: 0599\nIssue: x") == "Nour"
    assert customer_name("no name here") == ""


def test_local_time_is_store_time():
    # 08:00 UTC on 15 December is 10:00 in Hebron (UTC+2).
    assert local_time(datetime(2026, 12, 15, 8, 0)) == "Tue 15/12 10:00"


def prepare(db):
    with db.begin() as conn:
        conn.execute(text("INSERT INTO repair_services (service_name, category, expected_duration_min) "
                          "VALUES ('General', NULL, 30), ('Phone', 'smartphone', 45)"))
    add_slots(db, TODAY, days=2)
    return list_free_slots(db, now=NOW)


def book(db, slot_id, **changes):
    data = {"session_id": uuid.uuid4(), "service_id": service_for(db, "smartphone").service_id,
            "slot_id": slot_id, "device_description": "iPhone 13", "issue_summary": "Broken screen",
            "contact_reference": "Test User | 0590000000", "idempotency_key": new_idempotency_key()}
    result = create_repair_request(db, RepairRequestCreate(**{**data, **changes}), now=NOW)
    assert result.ok
    with db.connect() as conn:
        return conn.execute(text("SELECT request_id FROM repair_requests WHERE booking_reference = :r"),
                            {"r": result.reference}).scalar_one()


def slot_status(db, slot_id):
    with db.connect() as conn:
        return conn.execute(text("SELECT status FROM repair_slots WHERE slot_id = :id"), {"id": slot_id}).scalar_one()


def test_list_and_filter_bookings(db):
    slots = prepare(db)
    first = book(db, slots[0].slot_id)
    second = book(db, slots[1].slot_id)
    set_booking_status(db, first, "completed")
    assert [b.request_id for b in list_bookings(db)] == [second, first]      # newest first
    assert [b.request_id for b in list_bookings(db, "completed")] == [first]
    assert list_bookings(db, "nonsense") == []
    row = get_booking(db, second)
    assert row.contact == "Test User | 0590000000"
    assert row.service_name == "Phone"
    assert get_booking(db, 999999) is None


def test_cancel_frees_the_slot_and_it_can_be_booked_again(db):
    slots = prepare(db)
    slot = slots[0].slot_id
    request_id = book(db, slot)
    assert slot_status(db, slot) == "booked"
    assert slot not in [s.slot_id for s in list_free_slots(db, now=NOW)]

    assert set_booking_status(db, request_id, "cancelled").ok
    assert slot_status(db, slot) == "free"
    assert slot in [s.slot_id for s in list_free_slots(db, now=NOW)]
    assert get_booking(db, request_id).status == "cancelled"
    book(db, slot)   # the freed slot works for a new customer


def test_complete_keeps_the_slot_booked(db):
    slots = prepare(db)
    request_id = book(db, slots[0].slot_id)
    assert set_booking_status(db, request_id, "completed").ok
    assert slot_status(db, slots[0].slot_id) == "booked"


def test_final_statuses_cannot_change(db):
    slots = prepare(db)
    request_id = book(db, slots[0].slot_id)
    set_booking_status(db, request_id, "cancelled")
    for new in ("confirmed", "completed", "cancelled"):
        assert set_booking_status(db, request_id, new).error == "invalid_transition"
    assert slot_status(db, slots[0].slot_id) == "free"


def test_cancelling_twice_does_not_free_a_slot_that_was_rebooked(db):
    slots = prepare(db)
    slot = slots[0].slot_id
    old = book(db, slot)
    set_booking_status(db, old, "cancelled")
    book(db, slot)
    assert set_booking_status(db, old, "cancelled").error == "invalid_transition"
    assert slot_status(db, slot) == "booked"


def test_unknown_booking_and_status(db):
    prepare(db)
    assert set_booking_status(db, 12345, "cancelled").error == "not_found"
    assert set_booking_status(db, 12345, "banana").error == "invalid_status"


def make_ticket(db, reason="human requested", summary="Customer: Nour\nContact: 0599123456\nIssue: Late order"):
    ticket = StaffTicketCreate(session_id=uuid.uuid4(), reason=reason, summary=summary)
    assert create_support_ticket(db, ticket, new_idempotency_key()).ok
    with db.connect() as conn:
        return conn.execute(text("SELECT MAX(ticket_id) FROM staff_tickets")).scalar_one()


def test_ticket_status_changes_and_filters(db):
    first, second = make_ticket(db), make_ticket(db, reason="angry customer")
    assert [t.ticket_id for t in list_tickets(db)] == [second, first]
    assert set_ticket_status(db, first, "in_progress").ok
    assert [t.ticket_id for t in list_tickets(db, "in_progress")] == [first]
    assert [t.ticket_id for t in list_tickets(db, "open")] == [second]
    assert set_ticket_status(db, first, "resolved").ok
    assert set_ticket_status(db, first, "open").ok            # staff may reopen
    assert get_ticket(db, first).status == "open"


def test_ticket_errors(db):
    assert set_ticket_status(db, 4242, "resolved").error == "not_found"
    ticket = make_ticket(db)
    assert set_ticket_status(db, ticket, "done").error == "invalid_status"
    assert get_ticket(db, ticket).status == "open"


def test_ticket_text_is_returned_unchanged(db):
    # The page must show it as plain text. The tool does not rewrite it.
    payload = "<script>alert(1)</script> [link](http://x) مرحبا"
    ticket = make_ticket(db, reason="human requested", summary=f"Customer: Nour\nIssue: {payload}")
    assert payload in get_ticket(db, ticket).summary
