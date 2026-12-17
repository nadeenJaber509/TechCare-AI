"""MySQL schema checks: tables, foreign keys, CHECK/UNIQUE constraints, eligibility views, booking safety."""
from __future__ import annotations

import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from backend.db.connection import init_schema
from backend.db.review import ApprovalError, approve_product

# MySQL error codes (the driver maps CHECK violations to OperationalError, so assert on the code).
CHECK, DUPLICATE, FK_CHILD, FK_PARENT, DATA_TRUNCATED = 3819, 1062, 1452, 1451, 1265


@contextmanager
def db_error(code: int):
    """Expect a database error with this exact MySQL error code."""
    with pytest.raises(DBAPIError) as exc:
        yield
    assert exc.value.orig.args[0] == code, f"expected MySQL error {code}, got {exc.value.orig.args}"


EXPECTED_TABLES = {
    "products", "product_sources", "product_demo_prices", "demo_inventory", "repair_services", "repair_slots",
    "sessions", "messages", "agent_events", "repair_requests", "staff_tickets",
}
EXPECTED_VIEWS = {"v_customer_products", "v_customer_price_observations", "v_customer_demo_stock",
                  "v_customer_demo_selling_prices"}
EXPECTED_FKS = {  # (table, column) -> referenced table
    ("product_sources", "product_id"): "products",
    ("product_demo_prices", "product_id"): "products",
    ("product_demo_prices", "based_on_source_id"): "product_sources",
    ("demo_inventory", "product_id"): "products",
    ("messages", "session_id"): "sessions",
    ("agent_events", "session_id"): "sessions",
    ("staff_tickets", "session_id"): "sessions",
    ("repair_requests", "session_id"): "sessions",
    ("repair_requests", "service_id"): "repair_services",
    ("repair_requests", "slot_id"): "repair_slots",
    ("repair_requests", "product_id"): "products",
}


# ------------------------------------------------------------------ helpers
def add_product(conn, pid="LAP-901", *, status="verified", approved=False, reviewer=None,
                brand="TestBrand", model="Model", variant=None, specs="{}"):
    conn.execute(text(
        "INSERT INTO products (product_id, model_group_id, category, brand, model, variant, display_name,"
        " other_specs, verification_status, team_approved, reviewed_by) VALUES"
        " (:p, 'grp', 'laptop', :b, :m, :v, 'Display', :specs, :s, :a, :r)"),
        dict(p=pid, b=brand, m=model, v=variant or pid, specs=specs, s=status, a=approved, r=reviewer))


def add_source(conn, pid="LAP-901", *, price="100.00", currency="ILS", cstatus="confirmed",
               url="https://www.bluetech.ps/p/1", observed="2026-11-20"):
    conn.execute(text(
        "INSERT INTO product_sources (product_id, retailer_name, listing_url, reference_price, currency,"
        " currency_status, observed_on, listing_checked_on, notes) VALUES"
        " (:p, 'Blue Tech', :u, :price, :cur, :cs, :o, :o, 'n')"),
        dict(p=pid, u=url, price=price, cur=currency, cs=cstatus, o=observed))


def add_session(conn):
    sid = str(uuid.uuid4())
    conn.execute(text("INSERT INTO sessions (session_id, expires_at) VALUES (:s, :e)"),
                 dict(s=sid, e=datetime(2099, 1, 1)))
    return sid


def add_service_and_slots(conn, n_slots=1):
    conn.execute(text("INSERT INTO repair_services (service_name, expected_duration_min) VALUES ('svc', 30)"))
    base = datetime(2026, 12, 1, 7)
    for i in range(n_slots):
        conn.execute(text("INSERT INTO repair_slots (starts_at, ends_at) VALUES (:a, :b)"),
                     dict(a=base + timedelta(hours=i), b=base + timedelta(hours=i, minutes=30)))
    return conn.execute(text("SELECT MIN(service_id) FROM repair_services")).scalar_one()


def add_request(conn, sid, service_id, slot_id, key, status="confirmed", ref=None):
    conn.execute(text(
        "INSERT INTO repair_requests (booking_reference, session_id, service_id, slot_id, device_description,"
        " issue_summary, idempotency_key, status) VALUES (:ref, :s, :svc, :slot, 'laptop', 'issue', :k, :st)"),
        dict(ref=ref or f"TC-{uuid.uuid4().hex[:10]}", s=sid, svc=service_id, slot=slot_id, k=key, st=status))


# ------------------------------------------------------------------ structure
def test_all_tables_and_views_exist(db):
    with db.connect() as conn:
        rows = conn.execute(text(
            "SELECT TABLE_NAME, TABLE_TYPE FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()")).all()
    assert {n for n, t in rows if t == "BASE TABLE"} == EXPECTED_TABLES
    assert {n for n, t in rows if t == "VIEW"} == EXPECTED_VIEWS


def test_schema_init_is_idempotent(db):
    with db.begin() as conn:
        add_product(conn)
    init_schema(db)
    with db.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM products")).scalar_one() == 1


def test_foreign_keys_match_design(db):
    with db.connect() as conn:
        rows = conn.execute(text(
            "SELECT TABLE_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME FROM information_schema.KEY_COLUMN_USAGE "
            "WHERE TABLE_SCHEMA = DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL")).all()
    assert {((t, c), r) for t, c, r in rows} == set(EXPECTED_FKS.items())


def test_fk_rejects_unknown_parent(db):
    with db_error(FK_CHILD):
        with db.begin() as conn:
            add_source(conn, "NOPE-001")
    with db_error(FK_CHILD):
        with db.begin() as conn:
            conn.execute(text("INSERT INTO demo_inventory (product_id, stock_qty) VALUES ('NOPE-001', 1)"))
    with db_error(FK_CHILD):
        with db.begin() as conn:
            conn.execute(text("INSERT INTO messages (session_id, role, content) VALUES (:s, 'user', 'hi')"),
                         dict(s=str(uuid.uuid4())))


def test_product_with_sources_cannot_be_deleted(db):
    with db.begin() as conn:
        add_product(conn); add_source(conn)
    with db_error(FK_PARENT):
        with db.begin() as conn:
            conn.execute(text("DELETE FROM products WHERE product_id = 'LAP-901'"))


def test_deleting_session_cascades_messages_and_events_but_not_requests(db):
    with db.begin() as conn:
        sid = add_session(conn)
        conn.execute(text("INSERT INTO messages (session_id, role, content) VALUES (:s, 'user', 'hi')"), dict(s=sid))
        conn.execute(text("INSERT INTO agent_events (session_id, event_type) VALUES (:s, 'tool_call')"), dict(s=sid))
        conn.execute(text("DELETE FROM sessions WHERE session_id = :s"), dict(s=sid))
        assert conn.execute(text("SELECT COUNT(*) FROM messages")).scalar_one() == 0
        assert conn.execute(text("SELECT COUNT(*) FROM agent_events")).scalar_one() == 0
    with db.begin() as conn:
        sid = add_session(conn)
        svc = add_service_and_slots(conn)
        add_request(conn, sid, svc, 1, "k" * 16)
    with db_error(FK_PARENT):
        with db.begin() as conn:
            conn.execute(text("DELETE FROM sessions WHERE session_id = :s"), dict(s=sid))


# ------------------------------------------------------------------ CHECK constraints
@pytest.mark.parametrize("kwargs", [
    dict(price="0.00"),                                          # price must be > 0
    dict(price="-1.00"),
    dict(price="100.00", currency=None),                         # confirmed needs currency
    dict(price="100.00", currency="USD", cstatus="unconfirmed"), # unconfirmed must not carry currency
    dict(price=None, currency=None, cstatus="confirmed"),
    dict(price="100.00", currency=None, cstatus="not_listed"),   # not_listed must have no price
    dict(price="100.00", currency="usd"),                        # lowercase / malformed code
    dict(price="100.00", currency="US"),
])
def test_source_price_and_currency_constraints(db, kwargs):
    with db.begin() as conn:
        add_product(conn)
    with db_error(CHECK):
        with db.begin() as conn:
            add_source(conn, **kwargs)


@pytest.mark.parametrize("kwargs", [
    dict(price="100.00", currency=None, cstatus="unconfirmed"),
    dict(price=None, currency=None, cstatus="not_listed"),
    dict(price="100.00", currency="ILS", cstatus="confirmed"),
])
def test_source_valid_states_accepted(db, kwargs):
    with db.begin() as conn:
        add_product(conn)
        add_source(conn, **kwargs)


def test_source_price_null_is_stored_as_null_not_zero(db):
    with db.begin() as conn:
        add_product(conn)
        add_source(conn, price=None, currency=None, cstatus="not_listed")
        assert conn.execute(text("SELECT reference_price FROM product_sources")).scalar_one() is None


def test_approval_gate_constraints(db):
    for kwargs in (
        dict(status="candidate", approved=True, reviewer="Ali"),   # candidates can never be approved
        dict(status="rejected", approved=True, reviewer="Ali"),
        dict(status="verified", approved=True, reviewer=None),     # approval needs a named reviewer
    ):
        with db_error(CHECK):
            with db.begin() as conn:
                add_product(conn, **kwargs)
    with db.begin() as conn:
        add_product(conn, status="verified", approved=True, reviewer="Ali")


def test_product_value_constraints(db):
    with db_error(CHECK):
        with db.begin() as conn:
            conn.execute(text(
                "INSERT INTO products (product_id, model_group_id, category, brand, model, variant, display_name,"
                " ram_gb, other_specs) VALUES ('LAP-902','g','laptop','b','m','v','d', 0, '{}')"))
    with db_error(CHECK):
        with db.begin() as conn:
            add_product(conn, pid="LAP-903", specs='["not","object"]')
    with db_error(DATA_TRUNCATED):
        with db.begin() as conn:
            conn.execute(text(
                "INSERT INTO products (product_id, model_group_id, category, brand, model, variant, display_name,"
                " other_specs) VALUES ('X-1','g','gadget','b','m','v','d','{}')"))


def test_product_identity_is_unique_case_insensitively(db):
    with db.begin() as conn:
        add_product(conn, "LAP-901", brand="HP", model="Omni", variant="16GB")
    with db_error(DUPLICATE):
        with db.begin() as conn:
            add_product(conn, "LAP-902", brand="hp", model="OMNI", variant="16gb")
    with db.begin() as conn:  # same model group, different variant is fine
        add_product(conn, "LAP-903", brand="HP", model="Omni", variant="32GB")


def test_source_observation_history_and_uniqueness(db):
    with db.begin() as conn:
        add_product(conn)
        add_source(conn, observed="2026-11-20")
        add_source(conn, observed="2026-11-27", price="95.00")   # new date = new history row
    with db_error(DUPLICATE):
        with db.begin() as conn:
            add_source(conn, observed="2026-11-20")              # same observation twice


def test_demo_inventory_constraints(db):
    with db.begin() as conn:
        add_product(conn)
    for sql in ("INSERT INTO demo_inventory (product_id, stock_qty) VALUES ('LAP-901', -1)",
                "INSERT INTO demo_inventory (product_id, stock_qty, demo_only) VALUES ('LAP-901', 1, FALSE)"):
        with db_error(CHECK):
            with db.begin() as conn:
                conn.execute(text(sql))
    with db.begin() as conn:
        conn.execute(text("INSERT INTO demo_inventory (product_id, stock_qty) VALUES ('LAP-901', 0)"))


def test_slot_session_and_service_constraints(db):
    bad = [
        "INSERT INTO repair_slots (starts_at, ends_at) VALUES ('2026-12-01 10:00:00', '2026-12-01 10:00:00')",
        "INSERT INTO repair_slots (starts_at, ends_at) VALUES ('2026-12-01 10:00:00', '2026-12-01 09:00:00')",
        "INSERT INTO sessions (session_id, created_at, expires_at) VALUES "
        "('s1', '2026-12-01 10:00:00', '2026-12-01 09:00:00')",
        "INSERT INTO repair_services (service_name, expected_duration_min) VALUES ('x', 0)",
        "INSERT INTO repair_services (service_name, expected_duration_min, policy_source_id) VALUES ('y', 5, 'bad')",
    ]
    for sql in bad:
        with db_error(CHECK):
            with db.begin() as conn:
                conn.execute(text(sql))
    with db.begin() as conn:
        conn.execute(text("INSERT INTO repair_slots (starts_at, ends_at) VALUES ('2026-12-01 10:00:00','2026-12-01 11:00:00')"))
    with db_error(DUPLICATE):  # same start twice (single-resource MVP)
        with db.begin() as conn:
            conn.execute(text("INSERT INTO repair_slots (starts_at, ends_at) VALUES ('2026-12-01 10:00:00','2026-12-01 10:30:00')"))


# ------------------------------------------------------------------ booking safety
def test_slot_cannot_hold_two_active_requests_but_can_be_rebooked_after_cancel(db):
    with db.begin() as conn:
        sid = add_session(conn)
        svc = add_service_and_slots(conn)
        add_request(conn, sid, svc, 1, "first-key-0000001")
    with db_error(DUPLICATE):
        with db.begin() as conn:
            add_request(conn, sid, svc, 1, "second-key-000002")
    with db.begin() as conn:
        conn.execute(text("UPDATE repair_requests SET status = 'cancelled'"))
        add_request(conn, sid, svc, 1, "third-key-0000003")      # freed by cancellation
    with db_error(DUPLICATE):                          # but still only one active holder
        with db.begin() as conn:
            conn.execute(text("UPDATE repair_requests SET status = 'confirmed' WHERE idempotency_key = 'first-key-0000001'"))


def test_idempotency_key_and_booking_reference_are_unique(db):
    with db.begin() as conn:
        sid = add_session(conn)
        svc = add_service_and_slots(conn, n_slots=3)
        add_request(conn, sid, svc, 1, "same-key-00000001", ref="TC-AAA")
    with db_error(DUPLICATE):
        with db.begin() as conn:
            add_request(conn, sid, svc, 2, "same-key-00000001")
    with db_error(DUPLICATE):
        with db.begin() as conn:
            add_request(conn, sid, svc, 3, "other-key-0000002", ref="TC-AAA")


def test_idempotent_retry_returns_existing_booking(db):
    with db.begin() as conn:
        sid = add_session(conn)
        svc = add_service_and_slots(conn)
        add_request(conn, sid, svc, 1, "retry-key-0000001", ref="TC-RETRY")
    try:
        with db.begin() as conn:
            add_request(conn, sid, svc, 1, "retry-key-0000001")
        retried = None
    except DBAPIError as exc:
        assert exc.orig.args[0] == DUPLICATE
        with db.connect() as conn:
            retried = conn.execute(text(
                "SELECT booking_reference FROM repair_requests WHERE idempotency_key = 'retry-key-0000001'")).scalar_one()
    assert retried == "TC-RETRY"


def test_concurrent_claims_book_a_slot_exactly_once(db):
    """Guarded UPDATE pattern from design section 4: only the claim that changes one row proceeds."""
    with db.begin() as conn:
        sid = add_session(conn)
        svc = add_service_and_slots(conn)
    workers, barrier, wins, errors = 8, threading.Barrier(8), [], []

    def attempt(i: int) -> None:
        try:
            barrier.wait()
            with db.begin() as conn:
                claimed = conn.execute(text(
                    "UPDATE repair_slots SET status = 'booked' WHERE slot_id = 1 AND status = 'free'")).rowcount
                if claimed == 1:
                    add_request(conn, sid, svc, 1, f"concurrent-key-{i:04d}")
                    wins.append(i)
        except Exception as exc:  # surfaced below
            errors.append(exc)

    threads = [threading.Thread(target=attempt, args=(i,)) for i in range(workers)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert not errors, errors
    assert len(wins) == 1
    with db.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM repair_requests WHERE status <> 'cancelled'")).scalar_one() == 1
        assert conn.execute(text("SELECT status FROM repair_slots WHERE slot_id = 1")).scalar_one() == "booked"


# ------------------------------------------------------------------ eligibility views
def test_customer_views_only_expose_approved_verified_confirmed_data(db):
    with db.begin() as conn:
        add_product(conn, "LAP-901", status="candidate")                      # never customer-facing
        add_product(conn, "LAP-902", status="verified")                       # verified but not yet approved
        add_product(conn, "LAP-903", status="verified", approved=True, reviewer="Ali")
        add_product(conn, "LAP-904", status="verified", approved=True, reviewer="Ali")
        for pid in ("LAP-901", "LAP-902", "LAP-903"):
            add_source(conn, pid, url=f"https://www.bluetech.ps/{pid}")
        add_source(conn, "LAP-904", price="2100.00", currency=None, cstatus="unconfirmed",
                   url="https://www.cobrashop.ps/LAP-904")                    # approved, currency unconfirmed
        for pid in ("LAP-901", "LAP-902", "LAP-903", "LAP-904"):
            conn.execute(text("INSERT INTO demo_inventory (product_id, stock_qty) VALUES (:p, 3)"), dict(p=pid))
        conn.execute(text(
            "INSERT INTO product_demo_prices (product_id, selling_price_ils, status, reviewed_by, reviewed_at) "
            "VALUES ('LAP-903', 1234, 'approved', 'Ali', UTC_TIMESTAMP())"))
        conn.execute(text(
            "INSERT INTO product_demo_prices (product_id, proposed_price_ils, based_on_source_id, status) "
            "VALUES ('LAP-904', 2310, (SELECT source_id FROM product_sources WHERE product_id='LAP-904'), 'pending')"))
    with db.connect() as conn:
        products = {r[0] for r in conn.execute(text("SELECT product_id FROM v_customer_products"))}
        prices = {r[0] for r in conn.execute(text("SELECT product_id FROM v_customer_price_observations"))}
        stock = {r[0] for r in conn.execute(text("SELECT product_id FROM v_customer_demo_stock"))}
        demo_prices = {r[0] for r in conn.execute(text("SELECT product_id FROM v_customer_demo_selling_prices"))}
    assert products == {"LAP-903", "LAP-904"}
    assert prices == {"LAP-903"}          # unconfirmed currency excluded from price answers
    assert stock == {"LAP-903", "LAP-904"}
    assert demo_prices == {"LAP-903"}     # approved demo price and approved product required


def test_views_never_expose_internal_stock_label_or_team_fields(db):
    with db.connect() as conn:
        cols = {r[0] for r in conn.execute(text(
            "SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() "
            "AND TABLE_NAME LIKE 'v\\_customer\\_%'"))}
    assert not cols & {"source_stock_label", "team_approved", "reviewed_by", "notes", "verification_status"}


def test_review_api_enforces_gate(db):
    with db.begin() as conn:
        add_product(conn, "LAP-901", status="candidate")
        add_product(conn, "LAP-902", status="verified")
    with db.begin() as conn:
        with pytest.raises(ApprovalError, match="only source-verified"):
            approve_product(conn, "LAP-901", "Ali")
        with pytest.raises(ApprovalError, match="named reviewer"):
            approve_product(conn, "LAP-902", "  ")
        with pytest.raises(ApprovalError, match="unknown product"):
            approve_product(conn, "NOPE-1", "Ali")
        approve_product(conn, "LAP-902", "Ali")
    with db.connect() as conn:
        assert conn.execute(text("SELECT team_approved FROM products WHERE product_id='LAP-902'")).scalar_one() == 1


# ------------------------------------------------------------------ sessions, messages, events, tickets
def test_session_id_length_and_defaults(db):
    with db.begin() as conn:
        sid = add_session(conn)
        row = conn.execute(text("SELECT demo_only, language_preference, created_at FROM sessions WHERE session_id=:s"),
                           dict(s=sid)).one()
    assert row.demo_only == 1 and row.language_preference is None and row.created_at is not None
    with db_error(1406):  # Data too long for CHAR(36)
        with db.begin() as conn:
            conn.execute(text("INSERT INTO sessions (session_id, expires_at) VALUES (:s, '2099-01-01')"),
                         dict(s="x" * 37))


def test_message_role_enum_and_content(db):
    with db.begin() as conn:
        sid = add_session(conn)
        for role in ("user", "assistant", "tool"):
            conn.execute(text("INSERT INTO messages (session_id, role, content) VALUES (:s, :r, 'hello')"),
                         dict(s=sid, r=role))
    with db_error(DATA_TRUNCATED):
        with db.begin() as conn:
            conn.execute(text("INSERT INTO messages (session_id, role, content) VALUES (:s, 'system', 'x')"), dict(s=sid))
    with db_error(CHECK):
        with db.begin() as conn:
            conn.execute(text("INSERT INTO messages (session_id, role, content) VALUES (:s, 'user', '')"), dict(s=sid))


def test_agent_event_payload_and_latency(db):
    with db.begin() as conn:
        sid = add_session(conn)
        conn.execute(text("INSERT INTO agent_events (session_id, event_type, tool_name, success, latency_ms, redacted_payload)"
                          " VALUES (:s, 'tool_call', 'list_available_slots', TRUE, 0, '{\"slots\": 3}')"), dict(s=sid))
        conn.execute(text("INSERT INTO agent_events (session_id, event_type) VALUES (:s, 'note')"), dict(s=sid))  # optional fields
    with db_error(3140):  # invalid JSON text
        with db.begin() as conn:
            conn.execute(text("INSERT INTO agent_events (session_id, event_type, redacted_payload) VALUES (:s,'x','{oops')"), dict(s=sid))
    with db_error(CHECK):
        with db.begin() as conn:
            conn.execute(text("INSERT INTO agent_events (session_id, event_type, latency_ms) VALUES (:s,'x',-1)"), dict(s=sid))
    with db_error(CHECK):
        with db.begin() as conn:
            conn.execute(text("INSERT INTO agent_events (session_id, event_type) VALUES (:s,'  ')"), dict(s=sid))


def test_staff_ticket_lifecycle_and_constraints(db):
    with db.begin() as conn:
        sid = add_session(conn)
        conn.execute(text("INSERT INTO staff_tickets (session_id, reason, summary) VALUES (:s,'human requested','needs help')"),
                     dict(s=sid))
        assert conn.execute(text("SELECT status FROM staff_tickets")).scalar_one() == "open"   # default
        for status in ("in_progress", "resolved"):
            conn.execute(text("UPDATE staff_tickets SET status = :st"), dict(st=status))
            assert conn.execute(text("SELECT status FROM staff_tickets")).scalar_one() == status
    with db_error(DATA_TRUNCATED):
        with db.begin() as conn:
            conn.execute(text("UPDATE staff_tickets SET status = 'closed'"))
    with db_error(FK_CHILD):  # ticket must belong to an existing session
        with db.begin() as conn:
            conn.execute(text("INSERT INTO staff_tickets (session_id, reason, summary) VALUES ('nope','r','s')"))
    for reason, summary in (("", "s"), ("r", ""), ("   ", "s"), ("r", "   ")):
        with db_error(CHECK):
            with db.begin() as conn:
                conn.execute(text("INSERT INTO staff_tickets (session_id, reason, summary) VALUES (:s,:r,:m)"),
                             dict(s=sid, r=reason, m=summary))
    with db_error(FK_PARENT):  # a session with tickets cannot be purged silently
        with db.begin() as conn:
            conn.execute(text("DELETE FROM sessions WHERE session_id = :s"), dict(s=sid))


def test_ticket_status_filter_uses_index_for_staff_queue(db):
    with db.begin() as conn:
        sid = add_session(conn)
        for i in range(3):
            conn.execute(text("INSERT INTO staff_tickets (session_id, reason, summary, status) VALUES (:s,'r','s',:st)"),
                         dict(s=sid, st="open" if i < 2 else "resolved"))
    with db.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM staff_tickets WHERE status='open'")).scalar_one() == 2
        names = {r[2] for r in conn.execute(text("SHOW INDEX FROM staff_tickets"))}
    assert {"ix_tickets_status", "ix_tickets_session"} <= names


# ------------------------------------------------------------------ repair requests: remaining rules
def test_repair_request_status_enum_and_text_checks(db):
    with db.begin() as conn:
        sid = add_session(conn)
        svc = add_service_and_slots(conn, n_slots=4)
        for i, status in enumerate(("confirmed", "completed", "cancelled")):
            add_request(conn, sid, svc, i + 1, f"status-key-{i:07d}", status=status)
    with db_error(DATA_TRUNCATED):
        with db.begin() as conn:
            add_request(conn, sid, svc, 4, "status-key-9999999", status="pending")
    with db_error(CHECK):   # too-short idempotency key
        with db.begin() as conn:
            add_request(conn, sid, svc, 4, "short")
    with db_error(CHECK):   # blank issue summary
        with db.begin() as conn:
            conn.execute(text(
                "INSERT INTO repair_requests (booking_reference, session_id, service_id, slot_id, device_description,"
                " issue_summary, idempotency_key) VALUES ('TC-B', :s, :svc, 4, 'laptop', '  ', 'blank-summary-key-1')"),
                dict(s=sid, svc=svc))


def test_repair_request_catalog_device_is_optional_and_fk_checked(db):
    with db.begin() as conn:
        add_product(conn)
        sid = add_session(conn)
        svc = add_service_and_slots(conn, n_slots=2)
        conn.execute(text(
            "INSERT INTO repair_requests (booking_reference, session_id, service_id, slot_id, product_id, issue_summary,"
            " idempotency_key) VALUES ('TC-P', :s, :svc, 1, 'LAP-901', 'issue', 'catalog-device-key1')"), dict(s=sid, svc=svc))
    with db_error(FK_CHILD):   # unknown catalog product
        with db.begin() as conn:
            conn.execute(text(
                "INSERT INTO repair_requests (booking_reference, session_id, service_id, slot_id, product_id, issue_summary,"
                " idempotency_key) VALUES ('TC-Q', :s, :svc, 2, 'NOPE-001', 'issue', 'catalog-device-key2')"), dict(s=sid, svc=svc))
    with db_error(FK_PARENT):  # product referenced by a request cannot be deleted
        with db.begin() as conn:
            conn.execute(text("DELETE FROM products WHERE product_id = 'LAP-901'"))


def test_slot_and_service_fk_protection(db):
    with db.begin() as conn:
        sid = add_session(conn)
        svc = add_service_and_slots(conn, n_slots=2)
        add_request(conn, sid, svc, 1, "protect-key-000001")
    with db_error(FK_PARENT):
        with db.begin() as conn:
            conn.execute(text("DELETE FROM repair_slots WHERE slot_id = 1"))
    with db_error(FK_PARENT):
        with db.begin() as conn:
            conn.execute(text("DELETE FROM repair_services WHERE service_id = :s"), dict(s=svc))
    with db_error(FK_CHILD):   # unknown slot
        with db.begin() as conn:
            add_request(conn, sid, svc, 999, "unknown-slot-key-01")
    with db_error(FK_CHILD):   # unknown service
        with db.begin() as conn:
            add_request(conn, sid, 999, 2, "unknown-svc-key-001")   # slot 2 is free, so only the FK can fail
