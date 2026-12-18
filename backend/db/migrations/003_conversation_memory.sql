-- Apply manually to an existing installation after review. No data is deleted.
-- Legacy sessions retain NULL ownership and are inaccessible through chat history.
ALTER TABLE sessions ADD COLUMN owner_token_hash CHAR(64) NULL,
  ADD COLUMN title VARCHAR(100) NULL,
  ADD KEY ix_sessions_owner (owner_token_hash, created_at);
ALTER TABLE messages ADD COLUMN idempotency_key CHAR(36) NULL,
  ADD COLUMN product_ids JSON NULL,
  ADD UNIQUE KEY uq_messages_idempotency (idempotency_key);
