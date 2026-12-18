"""Owner-scoped chat persistence. The bearer token never enters the database."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError


class ConversationAccessError(PermissionError):
    pass


def new_owner_token() -> str:
    return secrets.token_urlsafe(32)


def _owner_hash(token: str) -> str:
    if not isinstance(token, str) or len(token) < 40:
        raise ConversationAccessError("Invalid conversation access token")
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def safe_title(first_message: str) -> str:
    """Derive a short topic without copying any customer text into the sidebar."""
    if re.search(r"ticket|support|repair|book|تذكرة|دعم|صيانة|حجز", first_message, re.I):
        return "Support conversation / محادثة دعم"
    if re.search(r"laptop|phone|tablet|product|price|stock|compare|حاسوب|لابتوب|هاتف|منتج|سعر|مخزون|قارن", first_message, re.I):
        return "Product question / سؤال عن منتج"
    if re.search(r"policy|warranty|return|delivery|payment|ضمان|إرجاع|سياسة|توصيل|دفع", first_message, re.I):
        return "Store policy / سياسة المتجر"
    return "Conversation / محادثة"


class ConversationRepository:
    def __init__(self, engine: Engine):
        self.engine = engine

    def _owned(self, conn, session_id: str, owner_hash: str) -> None:
        row = conn.execute(text("SELECT session_id FROM sessions WHERE session_id=:sid "
                                "AND owner_token_hash=:owner AND expires_at > :now"),
                           {"sid": session_id, "owner": owner_hash,
                            "now": datetime.now(timezone.utc).replace(tzinfo=None)}).first()
        if row is None:
            raise ConversationAccessError("Conversation unavailable")

    def create(self, token: str) -> str:
        sid = str(uuid.uuid4())
        with self.engine.begin() as conn:
            conn.execute(text("INSERT INTO sessions (session_id, owner_token_hash, expires_at, title) "
                              "VALUES (:sid, :owner, :expires, :title)"),
                         {"sid": sid, "owner": _owner_hash(token),
                          "expires": datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=365),
                          "title": "New conversation / محادثة جديدة"})
        return sid

    def create_with_exchange(self, token: str, question: str, answer: str,
                             product_ids: list[str] | None = None,
                             request_key: str | None = None) -> str:
        """Create the first thread and both messages in one transaction."""
        for value in (question, answer):
            if not isinstance(value, str) or not value.strip() or len(value) > 16000:
                raise ValueError("Invalid message length")
        ids = product_ids or []
        if len(ids) > 10 or any(not isinstance(i, str) or len(i) > 32 for i in ids):
            raise ValueError("Invalid product IDs")
        owner = _owner_hash(token)
        turn_id = uuid.UUID(request_key) if request_key else uuid.uuid4()
        user_key, assistant_key = str(uuid.uuid5(turn_id, "user")), str(uuid.uuid5(turn_id, "assistant"))
        with self.engine.begin() as conn:
            previous = conn.execute(text("SELECT m.session_id, m.role, m.content FROM messages m "
                                         "JOIN sessions s ON s.session_id=m.session_id "
                                         "WHERE s.owner_token_hash=:owner AND s.expires_at>:now "
                                         "AND m.idempotency_key IN (:uk,:ak)"),
                                    {"owner": owner, "uk": user_key, "ak": assistant_key,
                                     "now": datetime.now(timezone.utc).replace(tzinfo=None)}).all()
            if previous:
                if len(previous) != 2 or {row.role: row.content for row in previous} != {"user": question, "assistant": answer}:
                    raise ConversationAccessError("Turn key belongs to another exchange")
                return previous[0].session_id
            sid = str(uuid.uuid4())
            conn.execute(text("INSERT INTO sessions (session_id, owner_token_hash, expires_at, title) "
                              "VALUES (:sid, :owner, :expires, :title)"),
                         {"sid": sid, "owner": owner,
                          "expires": datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=365),
                          "title": safe_title(question)})
            for role, content, key, saved_ids in (("user", question, user_key, None),
                                                  ("assistant", answer, assistant_key, json.dumps(ids))):
                conn.execute(text("INSERT INTO messages (session_id, role, content, idempotency_key, product_ids) "
                                  "VALUES (:sid, :role, :content, :key, :ids)"),
                             {"sid": sid, "role": role, "content": content, "key": key, "ids": saved_ids})
        return sid

    def list(self, token: str, limit: int = 50, offset: int = 0) -> list[dict]:
        with self.engine.connect() as conn:
            rows = conn.execute(text("SELECT session_id, title FROM sessions WHERE owner_token_hash=:owner "
                                     "AND expires_at > :now ORDER BY created_at DESC, session_id DESC LIMIT :lim OFFSET :offset"),
                                {"owner": _owner_hash(token), "now": datetime.now(timezone.utc).replace(tzinfo=None),
                                 "lim": max(1, min(limit, 100)), "offset": max(0, offset)}).mappings().all()
        return [dict(row) for row in rows]

    def rename(self, token: str, sid: str, title: str) -> None:
        if not isinstance(title, str) or not title.strip() or len(title) > 100:
            raise ValueError("Invalid title")
        with self.engine.begin() as conn:
            self._owned(conn, sid, _owner_hash(token))
            conn.execute(text("UPDATE sessions SET title=:title WHERE session_id=:sid AND owner_token_hash=:owner"),
                         {"title": safe_title(title), "sid": sid, "owner": _owner_hash(token)})

    def save(self, token: str, sid: str, role: str, content: str, key: str,
             product_ids: list[str] | None = None) -> None:
        if role not in ("user", "assistant"):
            raise ValueError("Invalid message role")
        if not isinstance(content, str) or not content.strip() or len(content) > 16000:
            raise ValueError("Invalid message length")
        key = str(uuid.UUID(key))
        ids = product_ids or []
        if role == "user" and ids or len(ids) > 10 or any(not isinstance(i, str) or len(i) > 32 for i in ids):
            raise ValueError("Invalid product IDs")
        owner = _owner_hash(token)
        try:
            with self.engine.begin() as conn:
                self._owned(conn, sid, owner)
                existing = conn.execute(text("SELECT session_id, role, content FROM messages WHERE idempotency_key=:key"),
                                        {"key": key}).first()
                if existing:
                    if existing.session_id != sid or existing.role != role or existing.content != content:
                        raise ConversationAccessError("Message key belongs to another message")
                    return
                count = conn.execute(text("SELECT COUNT(*) FROM messages WHERE session_id=:sid"), {"sid": sid}).scalar_one()
                conn.execute(text("INSERT INTO messages (session_id, role, content, idempotency_key, product_ids) "
                                  "VALUES (:sid, :role, :content, :key, :ids)"),
                             {"sid": sid, "role": role, "content": content, "key": key,
                              "ids": json.dumps(ids) if role == "assistant" else None})
                if role == "user" and count == 0:
                    conn.execute(text("UPDATE sessions SET title=:title WHERE session_id=:sid AND owner_token_hash=:owner"),
                                 {"title": safe_title(content), "sid": sid, "owner": owner})
        except IntegrityError:
            with self.engine.connect() as conn:
                self._owned(conn, sid, owner)
                existing = conn.execute(text("SELECT session_id, role, content FROM messages WHERE idempotency_key=:key"),
                                        {"key": key}).first()
            if not existing or existing.session_id != sid or existing.role != role or existing.content != content:
                raise

    def load(self, token: str, sid: str, limit: int = 100) -> list[dict]:
        with self.engine.connect() as conn:
            self._owned(conn, sid, _owner_hash(token))
            rows = conn.execute(text("SELECT role, content, product_ids FROM "
                                     "(SELECT message_id, role, content, product_ids FROM messages "
                                     "WHERE session_id=:sid AND role IN ('user','assistant') "
                                     "ORDER BY message_id DESC LIMIT :lim) recent ORDER BY message_id"),
                                {"sid": sid, "lim": max(1, min(limit, 500))}).mappings().all()
        return [{"role": row["role"], "content": row["content"],
                 "product_ids": json.loads(row["product_ids"]) if row["product_ids"] else []}
                for row in rows]

    def save_exchange(self, token: str, sid: str, question: str, answer: str,
                      product_ids: list[str] | None = None, request_key: str | None = None) -> None:
        """Commit a user/assistant exchange together so failures leave no half turn."""
        for value in (question, answer):
            if not isinstance(value, str) or not value.strip() or len(value) > 16000:
                raise ValueError("Invalid message length")
        ids = product_ids or []
        if len(ids) > 10 or any(not isinstance(i, str) or len(i) > 32 for i in ids):
            raise ValueError("Invalid product IDs")
        owner = _owner_hash(token)
        turn_id = uuid.UUID(request_key) if request_key else uuid.uuid4()
        user_key = str(uuid.uuid5(turn_id, "user"))
        assistant_key = str(uuid.uuid5(turn_id, "assistant"))
        with self.engine.begin() as conn:
            self._owned(conn, sid, owner)
            prior = conn.execute(text("SELECT role, content FROM messages WHERE session_id=:sid "
                                      "AND idempotency_key IN (:user_key, :assistant_key)"),
                                 {"sid": sid, "user_key": user_key, "assistant_key": assistant_key}).all()
            if prior:
                if len(prior) != 2 or {row.role: row.content for row in prior} != {"user": question, "assistant": answer}:
                    raise ConversationAccessError("Turn key belongs to another exchange")
                return
            count = conn.execute(text("SELECT COUNT(*) FROM messages WHERE session_id=:sid"), {"sid": sid}).scalar_one()
            for role, content, saved_ids, key in (("user", question, None, user_key),
                                                  ("assistant", answer, json.dumps(ids), assistant_key)):
                conn.execute(text("INSERT INTO messages (session_id, role, content, idempotency_key, product_ids) "
                                  "VALUES (:sid, :role, :content, :key, :ids)"),
                             {"sid": sid, "role": role, "content": content,
                              "key": key, "ids": saved_ids})
            if count == 0:
                conn.execute(text("UPDATE sessions SET title=:title WHERE session_id=:sid AND owner_token_hash=:owner"),
                             {"title": safe_title(question), "sid": sid, "owner": owner})
