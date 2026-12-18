"""Deterministic persistence tests; SQLite only models the repository contract."""
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from backend.db.conversations import (ConversationAccessError, ConversationRepository,
                                      new_owner_token, safe_title)
from backend.agent.product_context import restore_product_ids, recommend_from_context
from backend.db.owner_identity import InvalidIdentity, oidc_owner_token
from backend.tools.products import Product
from decimal import Decimal


@pytest.fixture
def repo():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE sessions (session_id TEXT PRIMARY KEY, owner_token_hash TEXT, "
                          "title TEXT, created_at DATETIME DEFAULT CURRENT_TIMESTAMP, expires_at DATETIME)"))
        conn.execute(text("CREATE TABLE messages (message_id INTEGER PRIMARY KEY AUTOINCREMENT, "
                          "session_id TEXT, role TEXT, content TEXT, idempotency_key TEXT UNIQUE, product_ids TEXT)"))
    return ConversationRepository(engine)


def test_create_resume_order_and_new_chat(repo):
    token = new_owner_token()
    first, second = repo.create(token), repo.create(token)
    assert first != second
    repo.save_exchange(token, first, "مرحبا", "أهلاً")
    repo.save_exchange(token, first, "Which laptop?", "Here are options", ["LAP-001"])
    assert [m["content"] for m in repo.load(token, first)] == ["مرحبا", "أهلاً", "Which laptop?", "Here are options"]
    assert repo.load(token, second) == []
    assert {c["session_id"] for c in repo.list(token)} == {first, second}
    assert any(c["title"] == "Conversation / محادثة" for c in repo.list(token))
    assert repo.load(token, first)[-1]["product_ids"] == ["LAP-001"]


def test_empty_new_chat_is_not_saved_until_first_exchange(repo):
    token = new_owner_token()
    assert repo.list(token) == []
    sid = repo.create_with_exchange(token, "Hello", "Hi")
    assert [row["session_id"] for row in repo.list(token)] == [sid]
    assert len(repo.load(token, sid)) == 2


def test_failed_first_exchange_leaves_no_empty_conversation(repo):
    token = new_owner_token()
    with repo.engine.begin() as conn:
        conn.execute(text("CREATE TRIGGER reject_assistant BEFORE INSERT ON messages "
                          "WHEN NEW.role = 'assistant' BEGIN SELECT RAISE(FAIL, 'database unavailable'); END"))
    with pytest.raises(SQLAlchemyError):
        repo.create_with_exchange(token, "Hello", "Hi")
    assert repo.list(token) == []


def test_rerun_deduplication(repo):
    token, key = new_owner_token(), str(uuid.uuid4())
    sid = repo.create(token)
    repo.save_exchange(token, sid, "Hi", "Hello", request_key=key)
    repo.save_exchange(token, sid, "Hi", "Hello", request_key=key)
    assert len(repo.load(token, sid)) == 2
    with pytest.raises(ConversationAccessError):
        repo.save_exchange(token, sid, "Changed", "Hello", request_key=key)


def test_owner_isolation_and_rejection(repo):
    alice, bob = new_owner_token(), new_owner_token()
    sid = repo.create(alice)
    assert repo.list(bob) == []
    for action in (lambda: repo.load(bob, sid),
                   lambda: repo.rename(bob, sid, "Other"),
                   lambda: repo.save(bob, sid, "user", "Hi", str(uuid.uuid4())),
                   lambda: repo.save_exchange(bob, sid, "Hi", "Hello")):
        with pytest.raises(ConversationAccessError):
            action()
    with pytest.raises(ConversationAccessError):
        repo.load("bad", sid)


def test_validation_and_title_privacy(repo):
    token, sid = new_owner_token(), None
    sid = repo.create(token)
    with pytest.raises(ValueError):
        repo.save(token, sid, "system", "hidden", str(uuid.uuid4()))
    with pytest.raises(ValueError):
        repo.save_exchange(token, sid, "", "reply")
    assert safe_title("Please open a support ticket; call me 0599999999") == "Support conversation / محادثة دعم"
    assert safe_title("My email is a@example.com") == "Conversation / محادثة"


def test_database_failure_does_not_commit_half_exchange(repo):
    token = new_owner_token()
    sid = repo.create(token)
    with repo.engine.begin() as conn:
        conn.execute(text("CREATE TRIGGER reject_assistant BEFORE INSERT ON messages "
                          "WHEN NEW.role = 'assistant' BEGIN SELECT RAISE(FAIL, 'database unavailable'); END"))
    with pytest.raises(SQLAlchemyError):
        repo.save_exchange(token, sid, "Hi", "Hello")
    assert repo.load(token, sid) == []


def test_legacy_session_is_not_exposed(repo):
    with repo.engine.begin() as conn:
        conn.execute(text("INSERT INTO sessions(session_id, expires_at) VALUES (:sid, '2099-01-01')"),
                     {"sid": str(uuid.uuid4())})
    assert repo.list(new_owner_token()) == []


def test_restored_context_uses_current_approved_facts(repo):
    token, sid = new_owner_token(), None
    sid = repo.create(token)
    repo.save_exchange(token, sid, "Compare laptops", "Old price: 100 ILS", ["LAP-001", "LAP-002"])
    current = Product(product_id="LAP-001", display_name="Current laptop", category="laptop",
                      brand="Test", cpu=None, ram_gb=None, storage_gb=None, specs={},
                      price=Decimal("200"), currency="ILS", stock_qty=3)
    approved = {"LAP-001": current}
    ids = restore_product_ids(repo.load(token, sid), approved.get)
    assert ids == ["LAP-001"]
    assert "200.00" in recommend_from_context(lambda *_: {"content": "ignored"},
                                               "Which is cheapest?", [approved[pid] for pid in ids])


def test_oidc_refresh_and_reopen_restore_all_owner_conversations(repo):
    secret = "a stable owner derivation secret of sufficient length"
    identity = {"iss": "https://identity.example", "sub": "customer-1", "exp": 2000000000}
    first_session_token = oidc_owner_token(identity, secret, now=1000000000)
    first, second = repo.create(first_session_token), repo.create(first_session_token)
    repo.save_exchange(first_session_token, first, "Hello", "Hi")
    repo.save_exchange(first_session_token, second, "مرحبا", "أهلاً")
    # A new Streamlit session after refresh/reopening gets the same verified identity.
    reopened_token = oidc_owner_token(dict(identity), secret, now=1000000000)
    assert {row["session_id"] for row in repo.list(reopened_token)} == {first, second}
    assert repo.load(reopened_token, first)[0]["content"] == "Hello"
    assert repo.load(reopened_token, second)[0]["content"] == "مرحبا"
    assert repo.list(oidc_owner_token({**identity, "sub": "customer-2"}, secret, now=1000000000)) == []


def test_conversation_pages_remain_owner_scoped(repo):
    token, other = new_owner_token(), new_owner_token()
    ids = {repo.create(token) for _ in range(3)}
    repo.create(other)
    assert {row["session_id"] for page in (0, 1) for row in repo.list(token, limit=2, offset=page * 2)} == ids


@pytest.mark.parametrize("claims", [
    {"iss": "https://identity.example", "sub": "a", "exp": 999},
    {"iss": "https://identity.example", "sub": "", "exp": 2000},
    {"iss": "http://identity.example", "sub": "a", "exp": 2000},
    {"iss": "https://identity.example", "sub": "a"},
])
def test_invalid_or_expired_identity_is_rejected(claims):
    with pytest.raises(InvalidIdentity):
        oidc_owner_token(claims, "a stable owner derivation secret of sufficient length", now=1000)


def test_owner_secret_must_be_stable_and_sufficient():
    claims = {"iss": "https://identity.example", "sub": "a", "exp": 2000}
    with pytest.raises(InvalidIdentity):
        oidc_owner_token(claims, "short", now=1000)
    assert oidc_owner_token(claims, "one sufficiently long secret for owner A", now=1000) != oidc_owner_token(
        claims, "a different sufficiently long secret", now=1000)
