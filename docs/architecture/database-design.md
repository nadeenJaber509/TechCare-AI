
# TechCare AI — MySQL Database Design

> **Status:** Proposed architecture — team review required before implementation  
> **Version:** 0.1.0  
> **Date:** 2026-11-26  
> **Scope:** One fictional electronics store; 40 researched variants (30 source-checked, 10 candidates); 4 categories; three-person team

## 1. Goals and source-of-truth boundaries

- Store structured products, provenance, dated real retailer reference prices, and clearly marked fictional operating data in MySQL.
- Treat the 40-row research catalog as **research input**, not an automatically approved store catalog. Only records that pass the team's approval gate are eligible for customer-facing factual answers.
- Do **not** describe external retailer prices as prices actually offered by TechCare. Any customer-facing price must be labeled **retailer reference price**, with currency and observation date.
- Use separate **demo inventory** and **demo repair slots** to exercise the fictional store workflows. Never infer TechCare inventory from an external retailer's stock label.
- Keep approved fictional policy text in `data/knowledge_base/*.md`, indexed by the vector store. SQL may record a policy `source_id` or version for traceability, but is not the policy text store.
- Design for safe concurrent repair booking, minimal personal data, session-scoped data access, and later auditing.

## 2. Entity relationship diagram

```mermaid
erDiagram
    PRODUCTS ||--o{ PRODUCT_SOURCES : documented_by
    PRODUCTS ||--o| DEMO_INVENTORY : has
    SESSIONS ||--o{ MESSAGES : contains
    SESSIONS ||--o{ AGENT_EVENTS : records
    SESSIONS ||--o{ STAFF_TICKETS : creates
    SESSIONS ||--o{ REPAIR_REQUESTS : initiates
    REPAIR_SERVICES ||--o{ REPAIR_REQUESTS : requested_as
    REPAIR_SLOTS ||--o| REPAIR_REQUESTS : reserved_for
    PRODUCTS o|--o{ REPAIR_REQUESTS : device_model

    PRODUCTS {
      varchar product_id PK
      varchar model_group_id
      enum category
      varchar brand
      varchar model
      varchar variant
      varchar display_name
      json specs
      enum verification_status
      boolean team_approved
    }
    PRODUCT_SOURCES {
      bigint source_id PK
      varchar product_id FK
      varchar retailer_name
      text listing_url
      decimal reference_price
      varchar currency
      enum currency_status
      date observed_on
      varchar manufacturer_spec_url
    }
    DEMO_INVENTORY {
      varchar product_id PK,FK
      int stock_qty
      datetime updated_at
    }
    SESSIONS {
      char session_id PK
      datetime created_at
      datetime expires_at
    }
    MESSAGES {
      bigint message_id PK
      char session_id FK
      enum role
      text content
      datetime created_at
    }
    AGENT_EVENTS {
      bigint event_id PK
      char session_id FK
      varchar event_type
      json redacted_payload
      datetime created_at
    }
    REPAIR_SERVICES {
      int service_id PK
      varchar service_name
      int expected_duration_min
      boolean is_active
    }
    REPAIR_SLOTS {
      bigint slot_id PK
      datetime starts_at
      datetime ends_at
      enum status
    }
    REPAIR_REQUESTS {
      bigint request_id PK
      char session_id FK
      int service_id FK
      bigint slot_id FK
      varchar product_id FK
      varchar contact_reference
      varchar issue_summary
      varchar idempotency_key UK
      enum status
    }
    STAFF_TICKETS {
      bigint ticket_id PK
      char session_id FK
      enum status
      varchar reason
      text summary
    }
```

**Diagram note:** `PRODUCTS → REPAIR_REQUESTS` is optional: customers may request help with a device not in the store catalog. A single slot can be reserved by at most one active request in this simplified MVP. Actual FK/unique constraint implementation will be tested in MySQL.

## 3. Tables and fields

### 3.1 `products` — product identity and verified specifications

| Field | Type | Rule |
| --- | --- | --- |
| `product_id` | `VARCHAR(32)` PK | Stable ID from catalog, e.g., `LAP-001` |
| `model_group_id` | `VARCHAR(100)` | Group variants of one product line |
| `category` | `ENUM('laptop','smartphone','tablet','accessory')` | Required |
| `brand`, `model`, `variant`, `display_name` | `VARCHAR(...)` | Exact distinguishable model/variant |
| `cpu` | `VARCHAR(120)` nullable | Only if verified and relevant |
| `ram_gb`, `storage_gb` | `INT` nullable | Applicable units only |
| `other_specs` | `JSON` | Validated by category-specific Pydantic schemas |
| `verification_status` | `ENUM('candidate','verified','rejected')` | Source verification status |
| `team_approved` | `BOOLEAN DEFAULT FALSE` | Separate human approval gate |
| `updated_at` | `DATETIME` | Data provenance freshness |

**Uniqueness:** Normalize and enforce unique `(brand, model, variant)` in the ingestion layer and confirm through DB indexes where sensible. A model group is not unique: it intentionally contains variants. Candidates remain accessible to staff for review, but not trusted customer-facing recommendations.

### 3.2 `product_sources` — retailer evidence and reference prices

| Field | Type | Rule |
| --- | --- | --- |
| `source_id` | `BIGINT AUTO_INCREMENT` PK | Internal evidence ID |
| `product_id` | `VARCHAR(32)` FK | References `products.product_id` |
| `retailer_name` | `VARCHAR(120)` | Local retailer |
| `listing_url` | `TEXT` | Direct public product URL |
| `reference_price` | `DECIMAL(12,2)` nullable | Observed retailer amount, not TechCare sale price |
| `currency` | `CHAR(3)` nullable | `ILS`, `USD`, etc., only when confirmed |
| `raw_price_display` | `VARCHAR(80)` nullable | Exact display, including unusual symbols |
| `currency_status` | `ENUM('confirmed','unconfirmed','not_listed')` | Explicit uncertainty; block currency-dependent comparison when unconfirmed |
| `observed_on` | `DATE` | Date source was actually checked |
| `manufacturer_spec_url` | `TEXT` nullable | Matching manufacturer documentation |
| `source_stock_label` | `VARCHAR(80)` nullable | External site label only; never inventory |
| `notes` | `TEXT` | Conflicts, stale cache, licensing, observations |

Store **multiple source records** when price evidence is refreshed instead of overwriting history. Display only source-checked and approved observations with date/currency labeling. The three Cobra Shop ambiguous currency cases must remain unconfirmed until reviewed.

### 3.3 `demo_inventory` — fictional stock

`product_id` (PK + FK), `stock_qty INT NOT NULL DEFAULT 0 CHECK (stock_qty >= 0)`, `updated_at`, `demo_only BOOLEAN NOT NULL DEFAULT TRUE`. Only approved products should receive demo stock, and UI must indicate this is a prototype scenario.

### 3.4 `repair_services` — fictional service definitions

`service_id` (PK), `service_name`, `category` (nullable), `expected_duration_min`, `is_active`, `policy_source_id` (for example `TC-REP-01`), `updated_at`. Never present hypothetical service fees or warranty eligibility as manufacturer facts.

### 3.5 `repair_slots` — fictional availability

`slot_id` (PK), `starts_at DATETIME`, `ends_at DATETIME`, `status ENUM('free','booked','blocked')`, `created_at`. Persist UTC timestamps; show Palestine-local time in the UI with timezone conversion. Require `ends_at > starts_at`. Add an explicit uniqueness rule based on staff/resource assignment if simultaneous slots become a requirement.

### 3.6 `repair_requests` — confirmed action records

`request_id` (PK), `session_id` (FK), `service_id` (FK), `slot_id` (FK, unique for the MVP), `product_id` (FK nullable), `device_description` (nullable), `issue_summary`, `contact_reference` (nullable synthetic or consented test data), `idempotency_key VARCHAR(100) UNIQUE`, `status ENUM('confirmed','cancelled','completed')`, `created_at`. A proposed but unconfirmed booking belongs in server-side session/agent state, **not** as a confirmed request.

### 3.7 `sessions` and `messages`

`sessions`: `session_id` (server-generated PK), `created_at`, `expires_at`, optional `language_preference`, and demo-only flags.  
`messages`: `message_id` (PK), `session_id` (FK), `role ENUM('user','assistant','tool')`, `content`, `created_at`. Avoid raw voice recording storage; redact personal data where practical and apply a retention policy.

### 3.8 `staff_tickets`

`ticket_id` (PK), `session_id` (FK), `reason` (e.g., explicit human request, unavailable policy, booking failure), `summary`, `status ENUM('open','in_progress','resolved')`, `created_at`. Human handoff is a ticket, **not** a real-time call transfer.

### 3.9 `agent_events`

`event_id` (PK), `session_id` (FK), `event_type`, `tool_name` nullable, `success` nullable, `latency_ms` nullable, `redacted_payload JSON`, `created_at`. Never save API keys, full unredacted user credentials, or private voice samples in logs.

## 4. Booking transaction and explicit confirmation

1. `list_available_slots` is a read-only, validated tool. The LLM cannot choose arbitrary SQL.
2. Collect device/problem and minimal contact information. Create a **server-side proposed action** and display the full proposed booking to the customer.
3. Require explicit confirmation tied to that proposal; any changed slot/device/contact invalidates it.
4. Inside one MySQL transaction, atomically claim an available slot using a guarded update; proceed only if **one row** changed.
5. Insert the repair request with a **unique idempotency key**, then commit. If a retry uses the same key, return the existing booking. On failure, roll back and explain the conflict.
6. Return a generated booking reference. Test two concurrent attempts for the same slot and repeated confirmation messages.

## 5. Catalog import and search eligibility

- Input snapshots: `data/catalog/products_candidates.csv` (40 research rows) and `data/catalog/products_verified.csv` (30 source-checked rows as last reported).
- Validate header names, enum values, nulls, JSON, URLs, prices, dates, currency status, and duplicate variants with Pydantic **before** DB inserts.
- Import research data with provenance and `team_approved = FALSE` by default. Human review is a separate operation.
- Customer-facing `search_products` / `recommend_products` should select only approved, sufficiently evidenced records, and explicitly label reference prices and demo availability.
- Price-sensitive searches must exclude unconfirmed currency observations. A missing reference price is null, never zero.
- Support typed filters (`category`, `brand`, `ram_gb`, `storage_gb`, `max_price`, `currency`) and category-dependent specs. Normalize Arabic/English aliases in the application, not by guessing a SKU.
- Re-import should be repeatable without creating duplicate records. Prefer stable IDs and upsert rules plus historical source observations.

## 6. Data vs RAG: contract

| User question | Source of truth | Expected tool behavior |
| --- | --- | --- |
| "شو مواصفات هاللابتوب؟" | Approved structured `products` | `search_products` / `get_product` |
| "قديش سعره؟" | `product_sources` dated retailer reference | Return amount, currency, retailer and observation date; state **not TechCare live price** |
| "متوفر؟" | `demo_inventory` | Report **demo stock only**, not a real retailer's availability |
| "كم ضمانه؟" | Approved fictional policy passage | RAG with source ID; do not imply manufacturer warranty |
| "في موعد صيانة بكرا؟" | `repair_slots` | Read validated demo availability |
| "احجزلي" | `repair_requests` via transaction | Explicit confirmation required before write |

## 7. Implementation milestones and validation

**Phase A — Approve design:** Team of three reviews field names, retention, policy linkage, privacy and what counts as a customer-facing approved record.

**Phase B — Build schema:** Add MySQL DDL/migrations, indexes and FK constraints; create Pydantic domain models and tests.

**Phase C — Import:** Seed approved products/reference sources and demo-only operational data; keep rejected/unapproved research separate.

**Phase D — Tool contracts:** Implement read-only product/slot tools and a single safe booking write tool, without LLM-generated SQL.

**Phase E — Integration:** Connect LangGraph and RAG, then the text UI before the voice UI.

**Minimum automated checks:** 40 research rows and 16/10/6/8 category split; verified subset and candidate flags; unknown currency handling; source URL provenance; non-negative demo inventory; no double booking; idempotent retries; rejection of unconfirmed booking; foreign-key integrity; customer answers never claim a retailer reference price as a live TechCare price.

> **Design decision still open:** Actual customer authentication and phone/contact handling are intentionally outside the MVP until a privacy-safe approach is agreed. Use synthetic data in development and demos.
