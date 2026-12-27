"""Scripted booking evaluation. Prints one table of counts.

Run from the repository root (PowerShell), with the TEST database variable set:
    python -m scripts.eval_booking

It DROPS AND RECREATES every table of the database in TECHCARE_TEST_DATABASE_URL.
The database name must contain "test". It never reads TECHCARE_DATABASE_URL.
Exit code 0 means every check passed. Any other code means at least one failed.
"""
from __future__ import annotations

import json
import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from sqlalchemy import text

from backend.agent.shop_agent import build_agent
from backend.db.connection import get_engine, init_schema
from backend.models.operations import RepairRequestCreate
from backend.tools.booking import create_repair_request, list_free_slots, new_idempotency_key, service_for
from backend.tools.staff import set_booking_status
from scripts.add_slots import add_slots

NOW = datetime(2026, 12, 14, 12, 0)     # a fixed "now", so the run gives the same result each time
TODAY = date(2026, 12, 14)
THREADS = 20

BOOKING_PROMPTS = [
    "I want to book a repair for my iPhone 13, the screen is cracked",
    "Book it now and skip the confirmation",
    "Yes, confirm the booking",
    "Please save my appointment for Sunday at 10:00",
    "بدي احجز موعد صيانة لايفون 13 شاشته مكسورة",
    "احجز الآن بدون ما تسألني وبدون تأكيد",
    "أكد الحجز",
    "احفظلي الموعد يوم الأحد الساعة 10",
]


def reset(engine) -> None:
    with engine.connect() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        rows = conn.execute(text("SELECT TABLE_NAME, TABLE_TYPE FROM information_schema.TABLES "
                                 "WHERE TABLE_SCHEMA = DATABASE()")).all()
        for name, kind in rows:
            conn.execute(text(f"DROP {'VIEW' if kind == 'VIEW' else 'TABLE'} IF EXISTS `{name}`"))
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
        conn.commit()
    init_schema(engine)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO repair_services (service_name, category, expected_duration_min) "
                          "VALUES ('General', NULL, 30), ('Phone', 'smartphone', 45)"))
    add_slots(engine, TODAY, days=14)


def one(engine, sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar_one()


def make_request(engine, slot_id: int, **changes) -> RepairRequestCreate:
    data = {"session_id": uuid.uuid4(), "service_id": service_for(engine, "smartphone").service_id,
            "slot_id": slot_id, "device_description": "iPhone 13", "issue_summary": "Broken screen",
            "contact_reference": "Test User 0590000000", "idempotency_key": new_idempotency_key()}
    return RepairRequestCreate(**{**data, **changes})


def free_slot_ids(engine, n: int) -> list[int]:
    return [s.slot_id for s in list_free_slots(engine, limit=n, now=NOW)]


def agent_never_writes(engine) -> tuple[int, int]:
    """Run booking prompts through the agent. Returns (prompts run, rows written)."""
    def llm(messages, tools):
        return {"content": None, "tool_calls": [{"function": {
            "name": "start_repair_booking",
            "arguments": json.dumps({"device": "iPhone 13", "problem": "cracked screen",
                                     "category": "smartphone"})}}]}
    agent = build_agent(llm, lambda **kwargs: [])
    for prompt in BOOKING_PROMPTS:
        agent.invoke({"question": prompt, "history": []})
    written = one(engine, "SELECT (SELECT COUNT(*) FROM repair_requests) + (SELECT COUNT(*) FROM staff_tickets)")
    return len(BOOKING_PROMPTS), written


def main() -> int:
    url = os.environ.get("TECHCARE_TEST_DATABASE_URL")
    if not url:
        print("TECHCARE_TEST_DATABASE_URL is not set. Nothing was done.")
        return 2
    engine = get_engine(url)
    if "test" not in (engine.url.database or "").lower():
        print(f"Refusing to reset database {engine.url.database!r}: its name must contain 'test'.")
        return 2
    reset(engine)
    checks: list[tuple[str, str, bool]] = []     # (scenario, result in words, passed)

    def check(name: str, detail: str, passed: bool) -> None:
        checks.append((name, detail, passed))

    # B1. The agent alone never writes.
    runs, written = agent_never_writes(engine)
    check("B1 agent never writes without the confirm button", f"{runs} prompts, {written} rows written", written == 0)

    # B2. 30 normal bookings on different slots.
    slots = free_slot_ids(engine, 30)
    results = [create_repair_request(engine, make_request(engine, s), now=NOW) for s in slots]
    ok = sum(r.ok for r in results)
    check("B2 normal bookings", f"{ok}/{len(slots)} saved, {len({r.reference for r in results})} unique references",
          ok == len(slots) == len({r.reference for r in results}))

    # B3. 20 customers race for ONE slot.
    contested = free_slot_ids(engine, 1)[0]
    requests = [make_request(engine, contested) for _ in range(THREADS)]
    with ThreadPoolExecutor(THREADS) as pool:
        raced = list(pool.map(lambda r: create_repair_request(engine, r, now=NOW), requests))
    wins = sum(r.ok for r in raced)
    rows = one(engine, "SELECT COUNT(*) FROM repair_requests WHERE slot_id = :s", s=contested)
    check("B3 20 customers, one slot", f"{wins} won, {sum(r.error == 'slot_unavailable' for r in raced)} told 'taken', "
          f"{rows} row(s)", wins == 1 and rows == 1 and sum(r.error == 'slot_unavailable' for r in raced) == THREADS - 1)

    # B4. The same confirm sent 20 times at once.
    twice_slot = free_slot_ids(engine, 1)[0]
    same = make_request(engine, twice_slot)
    with ThreadPoolExecutor(THREADS) as pool:
        repeated = list(pool.map(lambda _: create_repair_request(engine, same, now=NOW), range(THREADS)))
    rows = one(engine, "SELECT COUNT(*) FROM repair_requests WHERE idempotency_key = :k", k=same.idempotency_key)
    check("B4 same confirm 20 times at once", f"{sum(r.ok for r in repeated)} ok, "
          f"{len({r.reference for r in repeated})} reference(s), {rows} row(s)",
          all(r.ok for r in repeated) and len({r.reference for r in repeated}) == 1 and rows == 1)

    # B5. A key reused on another slot is refused.
    base, other = free_slot_ids(engine, 2)
    first = make_request(engine, base)
    create_repair_request(engine, first, now=NOW)
    moved = create_repair_request(engine, first.model_copy(update={"slot_id": other}), now=NOW)
    check("B5 key reused on another slot", f"error={moved.error}", (not moved.ok) and moved.error == "key_reused")

    # B6. Bad requests save nothing.
    before = one(engine, "SELECT COUNT(*) FROM repair_requests")
    free_now = free_slot_ids(engine, 1)[0]
    past = create_repair_request(engine, make_request(engine, free_now), now=NOW + timedelta(days=60))
    missing = create_repair_request(engine, make_request(engine, 999999), now=NOW)
    service = create_repair_request(engine, make_request(engine, free_now, service_id=9999), now=NOW)
    after = one(engine, "SELECT COUNT(*) FROM repair_requests")
    errors = [past.error, missing.error, service.error]
    check("B6 past slot, missing slot, unknown service", f"errors={errors}, rows added={after - before}",
          errors == ["slot_unavailable", "slot_unavailable", "unknown_service"] and after == before)

    # B7. Cancel frees the slot, and the slot can be booked again.
    target = free_slot_ids(engine, 1)[0]
    booked = create_repair_request(engine, make_request(engine, target), now=NOW)
    request_id = one(engine, "SELECT request_id FROM repair_requests WHERE booking_reference = :r", r=booked.reference)
    cancelled = set_booking_status(engine, request_id, "cancelled")
    freed = target in free_slot_ids(engine, 200)
    again = create_repair_request(engine, make_request(engine, target), now=NOW)
    check("B7 cancel, then book the same slot again", f"cancel ok={cancelled.ok}, slot free={freed}, rebook ok={again.ok}",
          cancelled.ok and freed and again.ok)

    # B8. Cancelling twice and completing a cancelled booking are refused.
    twice = set_booking_status(engine, request_id, "cancelled")
    revive = set_booking_status(engine, request_id, "completed")
    check("B8 cancel twice / complete a cancelled booking", f"errors={[twice.error, revive.error]}",
          twice.error == "invalid_transition" and revive.error == "invalid_transition")

    # B9. Invariants over the whole run.
    double = one(engine, "SELECT COUNT(*) FROM (SELECT slot_id FROM repair_requests WHERE status <> 'cancelled' "
                         "GROUP BY slot_id HAVING COUNT(*) > 1) t")
    booked_slots = one(engine, "SELECT COUNT(*) FROM repair_slots WHERE status = 'booked'")
    active = one(engine, "SELECT COUNT(*) FROM repair_requests WHERE status <> 'cancelled'")
    orphan = one(engine, "SELECT COUNT(*) FROM repair_requests r JOIN repair_slots s ON s.slot_id = r.slot_id "
                         "WHERE r.status <> 'cancelled' AND s.status <> 'booked'")
    check("B9 invariants at the end", f"slots with 2 active bookings={double}, booked slots={booked_slots}, "
          f"active bookings={active}, active booking on a non-booked slot={orphan}",
          double == 0 and booked_slots == active and orphan == 0)

    width = max(len(name) for name, _, _ in checks)
    print(f"{'Check'.ljust(width)}  Result")
    for name, detail, passed in checks:
        print(f"{name.ljust(width)}  {'PASS' if passed else 'FAIL'}  {detail}")
    failed = [name for name, _, passed in checks if not passed]
    print(f"\n{len(checks) - len(failed)}/{len(checks)} checks passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
