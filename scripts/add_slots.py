"""Add free repair slots for the next days (demo data). Safe to run again.

    python -m scripts.add_slots
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from sqlalchemy import Engine, text

from backend.db.connection import get_engine
from backend.tools.booking import list_free_slots

LOCAL = ZoneInfo("Asia/Hebron")
HOURS = (10, 12, 14)   # inside support hours (TC-FAQ-03)
FRIDAY = 4


def slot_times(today: date, days: int = 14) -> list[tuple[datetime, datetime]]:
    """(start, end) pairs in UTC for the coming days, Fridays closed. Each slot is one hour."""
    slots = []
    for offset in range(1, days + 1):
        day = today + timedelta(days=offset)
        if day.weekday() == FRIDAY:
            continue
        for hour in HOURS:
            start = datetime.combine(day, time(hour), LOCAL).astimezone(timezone.utc).replace(tzinfo=None)
            slots.append((start, start + timedelta(hours=1)))
    return slots


def add_slots(engine: Engine, today: date, days: int = 14) -> int:
    """Insert the missing slots. Existing ones (also booked ones) are not touched."""
    added = 0
    with engine.begin() as conn:
        for start, end in slot_times(today, days):
            exists = conn.execute(text("SELECT 1 FROM repair_slots WHERE starts_at = :start"),
                                  {"start": start}).first()
            if not exists:
                conn.execute(text("INSERT INTO repair_slots (starts_at, ends_at, status) "
                                  "VALUES (:start, :end, 'free')"), {"start": start, "end": end})
                added += 1
    return added


def main() -> None:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    engine = get_engine()
    print(f"Added {add_slots(engine, datetime.now(LOCAL).date())} slots.")
    print("Next free slots (local time):")
    for slot in list_free_slots(engine, limit=4):
        local = slot.starts_at.replace(tzinfo=timezone.utc).astimezone(LOCAL)
        print(f"  {slot.slot_id}: {local:%a %d/%m %H:%M}")


if __name__ == "__main__":
    main()
