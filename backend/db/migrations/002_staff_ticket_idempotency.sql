-- Apply once to an existing TechCare database before enabling ticket submission.
-- Existing tickets retain NULL; MySQL permits multiple NULLs in a UNIQUE index.
ALTER TABLE staff_tickets
  ADD COLUMN idempotency_key VARCHAR(100) NULL,
  ADD UNIQUE KEY uq_tickets_idempotency (idempotency_key);
