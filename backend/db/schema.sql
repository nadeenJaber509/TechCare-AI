-- TechCare AI - MySQL 8.0.19+ schema (utf8mb4).
-- Source of truth: docs/architecture/database-design.md (v0.1.0).
-- Idempotent: safe to run repeatedly (CREATE ... IF NOT EXISTS / CREATE OR REPLACE VIEW).
-- Every statement ends with ";" at end of line; no ";" appears inside a statement.

-- ---------------------------------------------------------------------------
-- 1. Catalog: product identity, retailer evidence, fictional demo stock
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS products (
  product_id          VARCHAR(32)  NOT NULL,
  model_group_id      VARCHAR(100) NOT NULL,
  category            ENUM('laptop','smartphone','tablet','accessory') NOT NULL,
  brand               VARCHAR(80)  NOT NULL,
  model               VARCHAR(160) NOT NULL,
  variant             VARCHAR(255) NOT NULL,
  display_name        VARCHAR(255) NOT NULL,
  cpu                 VARCHAR(120) NULL,
  ram_gb              INT          NULL,
  storage_gb          INT          NULL,
  other_specs         JSON         NOT NULL,
  verification_status ENUM('candidate','verified','rejected') NOT NULL DEFAULT 'candidate',
  team_approved       BOOLEAN      NOT NULL DEFAULT FALSE,
  reviewed_by         VARCHAR(120) NULL,
  created_at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (product_id),
  UNIQUE KEY uq_products_identity (brand, model, variant),
  KEY ix_products_group (model_group_id),
  KEY ix_products_category (category, verification_status, team_approved),
  CONSTRAINT ck_products_ram     CHECK (ram_gb IS NULL OR ram_gb > 0),
  CONSTRAINT ck_products_storage CHECK (storage_gb IS NULL OR storage_gb > 0),
  CONSTRAINT ck_products_specs   CHECK (JSON_TYPE(other_specs) = 'OBJECT'),
  -- Human approval gate: only source-checked rows with a named reviewer can be approved.
  CONSTRAINT ck_products_approval CHECK (NOT team_approved
                                         OR (verification_status = 'verified' AND reviewed_by IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS product_sources (
  source_id             BIGINT        NOT NULL AUTO_INCREMENT,
  product_id            VARCHAR(32)   NOT NULL,
  retailer_name         VARCHAR(120)  NOT NULL,
  listing_url           TEXT          NOT NULL,
  listing_url_hash      CHAR(64) GENERATED ALWAYS AS (SHA2(listing_url, 256)) STORED,
  reference_price       DECIMAL(12,2) NULL,   -- retailer reference price, NOT a TechCare price; NULL = not listed, never 0
  currency              CHAR(3)       NULL,   -- only when confirmed
  raw_price_display     VARCHAR(80)   NULL,
  currency_status       ENUM('confirmed','unconfirmed','not_listed') NOT NULL,
  observed_on           DATE          NOT NULL,
  listing_checked_on    DATE          NOT NULL,
  manufacturer_spec_url TEXT          NULL,
  source_stock_label    VARCHAR(80)   NULL,   -- external site wording only; never TechCare inventory
  notes                 TEXT          NOT NULL,
  created_at            DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at            DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (source_id),
  -- Re-importing the same observation updates it; a new observed_on date adds history.
  UNIQUE KEY uq_sources_observation (product_id, retailer_name, listing_url_hash, observed_on),
  KEY ix_sources_product (product_id, observed_on),
  CONSTRAINT fk_sources_product FOREIGN KEY (product_id) REFERENCES products (product_id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT ck_sources_price    CHECK (reference_price IS NULL OR reference_price > 0),
  CONSTRAINT ck_sources_currency CHECK (currency IS NULL OR REGEXP_LIKE(currency, '^[A-Z]{3}$', 'c')),
  -- Explicit uncertainty: confirmed = price+currency, unconfirmed = price only, not_listed = neither.
  CONSTRAINT ck_sources_status CHECK (
       (currency_status = 'confirmed'   AND reference_price IS NOT NULL AND currency IS NOT NULL)
    OR (currency_status = 'unconfirmed' AND reference_price IS NOT NULL AND currency IS NULL)
    OR (currency_status = 'not_listed'  AND reference_price IS NULL     AND currency IS NULL)
  )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS product_demo_prices (
  product_id          VARCHAR(32)   NOT NULL,
  proposed_price_ils  DECIMAL(12,2) NULL,
  selling_price_ils   DECIMAL(12,2) NULL,
  status              ENUM('pending','approved','rejected','unavailable') NOT NULL,
  based_on_source_id  BIGINT        NULL,
  reviewed_by         VARCHAR(120)  NULL,
  reviewed_at         DATETIME      NULL,
  created_at          DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at          DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (product_id),
  KEY ix_demo_prices_status (status),
  CONSTRAINT fk_demo_prices_product FOREIGN KEY (product_id) REFERENCES products (product_id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_demo_prices_source FOREIGN KEY (based_on_source_id) REFERENCES product_sources (source_id)
    ON DELETE RESTRICT,
  CONSTRAINT ck_demo_prices_positive CHECK (
    (proposed_price_ils IS NULL OR proposed_price_ils > 0)
    AND (selling_price_ils IS NULL OR selling_price_ils > 0)
  ),
  CONSTRAINT ck_demo_prices_state CHECK (
       (status = 'pending' AND proposed_price_ils IS NOT NULL AND based_on_source_id IS NOT NULL
                            AND selling_price_ils IS NULL AND reviewed_by IS NULL AND reviewed_at IS NULL)
    OR (status = 'approved' AND selling_price_ils IS NOT NULL
                             AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)
    OR (status = 'rejected' AND proposed_price_ils IS NOT NULL AND selling_price_ils IS NULL
                             AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)
    OR (status = 'unavailable' AND proposed_price_ils IS NULL AND selling_price_ils IS NULL
                                 AND based_on_source_id IS NULL AND reviewed_by IS NULL AND reviewed_at IS NULL)
  )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS demo_inventory (
  product_id VARCHAR(32) NOT NULL,
  stock_qty  INT         NOT NULL DEFAULT 0,
  demo_only  BOOLEAN     NOT NULL DEFAULT TRUE,
  updated_at DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (product_id),
  CONSTRAINT fk_inventory_product FOREIGN KEY (product_id) REFERENCES products (product_id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT ck_inventory_qty  CHECK (stock_qty >= 0),
  CONSTRAINT ck_inventory_demo CHECK (demo_only = TRUE)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------------
-- 2. Repair workflow (fictional)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS repair_services (
  service_id            INT          NOT NULL AUTO_INCREMENT,
  service_name          VARCHAR(120) NOT NULL,
  category              ENUM('laptop','smartphone','tablet','accessory') NULL,
  expected_duration_min INT          NOT NULL,
  is_active             BOOLEAN      NOT NULL DEFAULT TRUE,
  policy_source_id      VARCHAR(20)  NULL,   -- traceability to data/knowledge_base, e.g. TC-REP-01
  updated_at            DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (service_id),
  UNIQUE KEY uq_services_name (service_name),
  CONSTRAINT ck_services_duration CHECK (expected_duration_min > 0),
  CONSTRAINT ck_services_policy   CHECK (policy_source_id IS NULL
                                         OR REGEXP_LIKE(policy_source_id, '^TC-[A-Z]{2,5}-[0-9]{2}$', 'c'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS repair_slots (
  slot_id    BIGINT   NOT NULL AUTO_INCREMENT,
  starts_at  DATETIME NOT NULL,   -- UTC
  ends_at    DATETIME NOT NULL,   -- UTC
  status     ENUM('free','booked','blocked') NOT NULL DEFAULT 'free',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (slot_id),
  UNIQUE KEY uq_slots_start (starts_at),   -- single-resource MVP
  KEY ix_slots_status (status, starts_at),
  CONSTRAINT ck_slots_range CHECK (ends_at > starts_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------------
-- 3. Sessions, messages, agent events
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS sessions (
  session_id          CHAR(36)    NOT NULL,   -- server-generated UUID
  owner_token_hash    CHAR(64)    NULL,       -- NULL for legacy booking/ticket sessions
  title               VARCHAR(100) NULL,
  created_at          DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at          DATETIME    NOT NULL,
  language_preference VARCHAR(16) NULL,
  demo_only           BOOLEAN     NOT NULL DEFAULT TRUE,
  PRIMARY KEY (session_id),
  KEY ix_sessions_owner (owner_token_hash, created_at),
  KEY ix_sessions_expires (expires_at),
  CONSTRAINT ck_sessions_expiry CHECK (expires_at > created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS messages (
  message_id BIGINT   NOT NULL AUTO_INCREMENT,
  session_id CHAR(36) NOT NULL,
  role       ENUM('user','assistant','tool') NOT NULL,
  content    TEXT     NOT NULL,
  idempotency_key CHAR(36) NULL,
  product_ids JSON NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (message_id),
  UNIQUE KEY uq_messages_idempotency (idempotency_key),
  KEY ix_messages_session (session_id, created_at),
  CONSTRAINT fk_messages_session FOREIGN KEY (session_id) REFERENCES sessions (session_id)
    ON DELETE CASCADE,
  CONSTRAINT ck_messages_content CHECK (CHAR_LENGTH(content) > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS agent_events (
  event_id         BIGINT      NOT NULL AUTO_INCREMENT,
  session_id       CHAR(36)    NOT NULL,
  event_type       VARCHAR(64) NOT NULL,
  tool_name        VARCHAR(64) NULL,
  success          BOOLEAN     NULL,
  latency_ms       INT         NULL,
  redacted_payload JSON        NULL,
  created_at       DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (event_id),
  KEY ix_events_session (session_id, created_at),
  CONSTRAINT fk_events_session FOREIGN KEY (session_id) REFERENCES sessions (session_id)
    ON DELETE CASCADE,
  CONSTRAINT ck_events_latency CHECK (latency_ms IS NULL OR latency_ms >= 0),
  CONSTRAINT ck_events_type    CHECK (CHAR_LENGTH(TRIM(event_type)) > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------------
-- 4. Confirmed actions: repair requests and staff tickets
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS repair_requests (
  request_id         BIGINT       NOT NULL AUTO_INCREMENT,
  booking_reference  VARCHAR(24)  NOT NULL,
  session_id         CHAR(36)     NOT NULL,
  service_id         INT          NOT NULL,
  slot_id            BIGINT       NOT NULL,
  product_id         VARCHAR(32)  NULL,      -- optional: device may not be in the catalog
  device_description VARCHAR(255) NULL,
  issue_summary      VARCHAR(500) NOT NULL,
  contact_reference  VARCHAR(120) NULL,      -- synthetic or consented test data only
  idempotency_key    VARCHAR(100) NOT NULL,
  status             ENUM('confirmed','cancelled','completed') NOT NULL DEFAULT 'confirmed',
  -- A slot may be held by at most one non-cancelled request; cancelling frees it for rebooking.
  active_slot_id     BIGINT GENERATED ALWAYS AS (IF(status = 'cancelled', NULL, slot_id)) STORED,
  created_at         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (request_id),
  UNIQUE KEY uq_requests_idempotency (idempotency_key),
  UNIQUE KEY uq_requests_reference (booking_reference),
  UNIQUE KEY uq_requests_active_slot (active_slot_id),
  KEY ix_requests_session (session_id),
  CONSTRAINT fk_requests_session FOREIGN KEY (session_id) REFERENCES sessions (session_id)
    ON DELETE RESTRICT,
  CONSTRAINT fk_requests_service FOREIGN KEY (service_id) REFERENCES repair_services (service_id)
    ON DELETE RESTRICT,
  CONSTRAINT fk_requests_slot    FOREIGN KEY (slot_id)    REFERENCES repair_slots (slot_id)
    ON DELETE RESTRICT,
  CONSTRAINT fk_requests_product FOREIGN KEY (product_id) REFERENCES products (product_id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  -- Mirrors the API payload rules (RepairRequestCreate) so bad rows cannot enter by another path.
  CONSTRAINT ck_requests_text CHECK (CHAR_LENGTH(TRIM(issue_summary)) > 0
                                     AND CHAR_LENGTH(TRIM(booking_reference)) > 0
                                     AND CHAR_LENGTH(idempotency_key) >= 16)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS staff_tickets (
  ticket_id  BIGINT       NOT NULL AUTO_INCREMENT,
  session_id CHAR(36)     NOT NULL,
  reason     VARCHAR(255) NOT NULL,
  summary    TEXT         NOT NULL,
  idempotency_key VARCHAR(100) NULL,
  status     ENUM('open','in_progress','resolved') NOT NULL DEFAULT 'open',
  created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (ticket_id),
  UNIQUE KEY uq_tickets_idempotency (idempotency_key),
  KEY ix_tickets_status (status, created_at),
  KEY ix_tickets_session (session_id),
  CONSTRAINT fk_tickets_session FOREIGN KEY (session_id) REFERENCES sessions (session_id)
    ON DELETE RESTRICT,
  CONSTRAINT ck_tickets_text CHECK (CHAR_LENGTH(TRIM(reason)) > 0 AND CHAR_LENGTH(TRIM(summary)) > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------------
-- 5. Customer-facing views: the DB-level eligibility gate
--    Candidates and unreviewed rows never appear here.
-- ---------------------------------------------------------------------------

CREATE OR REPLACE VIEW v_customer_products AS
SELECT product_id, model_group_id, category, brand, model, variant, display_name,
       cpu, ram_gb, storage_gb, other_specs
FROM products
WHERE team_approved = TRUE AND verification_status = 'verified';

-- Dated retailer reference prices only (confirmed currency); NOT TechCare live prices.
CREATE OR REPLACE VIEW v_customer_price_observations AS
SELECT s.source_id, s.product_id, s.retailer_name, s.listing_url, s.reference_price,
       s.currency, s.observed_on, s.manufacturer_spec_url
FROM product_sources s
JOIN products p ON p.product_id = s.product_id
WHERE p.team_approved = TRUE AND p.verification_status = 'verified'
  AND s.currency_status = 'confirmed' AND s.reference_price IS NOT NULL;

-- Demo stock of approved products only; callers must label it "demo stock".
CREATE OR REPLACE VIEW v_customer_demo_stock AS
SELECT d.product_id, d.stock_qty
FROM demo_inventory d
JOIN products p ON p.product_id = d.product_id
WHERE p.team_approved = TRUE AND p.verification_status = 'verified';

CREATE OR REPLACE VIEW v_customer_demo_selling_prices AS
SELECT d.product_id, d.selling_price_ils
FROM product_demo_prices d
JOIN products p ON p.product_id = d.product_id
WHERE d.status = 'approved' AND d.selling_price_ils IS NOT NULL
  AND p.team_approved = TRUE AND p.verification_status = 'verified';
