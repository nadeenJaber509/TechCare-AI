# Database Foundation - Implementation Notes

Implements Phase B/C of [`database-design.md`](database-design.md): MySQL DDL, Pydantic validation,
idempotent seed, tests. Target: **MySQL 8.0.19+** (CHECK constraints and `INSERT ... AS new` syntax).

## Layout

| Path | Purpose |
| --- | --- |
| `backend/db/schema.sql` | All tables, FKs, CHECK/UNIQUE constraints and three customer-facing views |
| `backend/db/connection.py` | Engine from `TECHCARE_DATABASE_URL`; `init_schema()` (idempotent) |
| `backend/db/seed.py` | Upsert importers for catalog, sources and fictional demo data |
| `backend/db/review.py` | Human approval gate (`approve_product`, `revoke_approval`) |
| `backend/models/catalog.py` | CSV row -> `ProductIn` / `ProductSourceIn`; category-specific specs |
| `backend/models/operations.py` | Demo stock, services, slots, repair-request and ticket payloads |
| `scripts/seed_catalog.py`, `scripts/review_products.py` | CLIs |
| `data/demo/*.csv` | **Fictional** demo stock, repair services and slots |
| `tests/test_models_validation.py` / `test_database_schema.py` / `test_seed_import.py` | Test suites |

## Run

```bash
pip install -r requirements.txt
export TECHCARE_DATABASE_URL='mysql+pymysql://USER:PASSWORD@127.0.0.1:3306/techcare?charset=utf8mb4'
python -m scripts.seed_catalog --dry-run                       # validate CSVs only, no DB needed
python -m scripts.seed_catalog --init-schema --with-demo-data  # create schema + seed (re-runnable)
python -m scripts.review_products approve LAP-001 --reviewer "Name"

export TECHCARE_TEST_DATABASE_URL='mysql+pymysql://USER:PASSWORD@127.0.0.1:3306/techcare_test?charset=utf8mb4'
python -m pytest -q       # DB tests are skipped (not failed) when this variable is unset
```

## CSV -> database mapping

| CSV column | Column | Note |
| --- | --- | --- |
| `listed_price` / `listed_currency` | `product_sources.reference_price` / `currency` | Dated retailer reference evidence only; never the TechCare selling price |
| `listed_price_display` | `raw_price_display` | Kept verbatim (e.g. `2500.00 $`) |
| `currency_status` | `currency_status` | `not_applicable` -> `not_listed` |
| `price_checked_on` (else `checked_on`) | `observed_on` | Date of the observation |
| `checked_on` | `listing_checked_on` | |
| `local_listing_url` | `listing_url` | |
| `usage_notes` | `product_sources.notes` | |
| `source_stock_label` | `product_sources.source_stock_label` | External wording only; never copied into inventory |
| `reviewed_by` | `products.reviewed_by` | Stored, but import never sets `team_approved` |

`data/catalog/products_candidates.csv` (40 rows) is the import source. `products_verified.csv` is
cross-checked to be exactly its `verified` subset and fails the run if it drifts.

## TechCare demo selling prices

Each product has one independent row in `product_demo_prices`. Catalog import proposes a whole-ILS
price equal to the reference price (without markup) only when the source observation has confirmed `ILS` currency; otherwise the
price state is `unavailable`. The proposal records its source observation and stays `pending`.
Retailer observations and their provenance remain unchanged. No proposal is a TechCare price until
a named reviewer approves it, and product approval remains a separate prerequisite.

Customer product tools read `v_customer_demo_selling_prices`, which exposes only approved ILS
selling prices for verified, team-approved products. Search budgets filter on this selling price;
unapproved, missing, USD, and unconfirmed reference amounts do not become customer prices.

Preview and apply the additive, rerunnable migration (the preview makes no database connection):

```bash
./.venv/bin/python -m scripts.migrate_demo_prices
./.venv/bin/python -m scripts.migrate_demo_prices --apply
```

Generate the review report and approve prices only after separate human review:

```bash
./.venv/bin/python -m scripts.report_demo_prices
./.venv/bin/python -m scripts.review_demo_prices LAP-001 --reviewer "Name"
```

The report is not an approval action. The migration is limited to creating the new table/view and
backfilling/upserting proposal rows; it does not drop, truncate, or rewrite existing source rows.

## Differences from `database-design.md` (please review)

1. **Added columns:** `products.reviewed_by`, `product_sources.listing_checked_on`, `product_sources.listing_url_hash`
   (generated; lets MySQL enforce uniqueness on a `TEXT` URL), `repair_requests.booking_reference`
   (design section 4 requires a generated reference), `created_at` timestamps.
2. **Approval is enforced in the DB:** `CHECK (NOT team_approved OR (verification_status='verified' AND reviewed_by IS NOT NULL))`.
3. **Customer-facing views** `v_customer_products`, `v_customer_price_observations`, `v_customer_demo_stock`
   hide candidates, unreviewed rows and unconfirmed-currency prices at the SQL level. Tools should read these.
4. **Slot uniqueness refined:** instead of a plain `UNIQUE(slot_id)`, a generated `active_slot_id` (NULL when
   the request is cancelled) is unique, so a cancelled booking frees its slot for rebooking but two active
   bookings of one slot are impossible.
5. **`product_sources` history:** unique on `(product_id, retailer_name, listing_url_hash, observed_on)`:
   re-import refreshes the same observation; a new observation date adds a history row.
6. **Demo stock rule:** seeded only for `verified` products (none are `team_approved` yet), and it stays
   invisible in `v_customer_demo_stock` until the product is approved.
7. `demo_inventory.demo_only` is `CHECK (demo_only = TRUE)`; `repair_slots.starts_at` is unique (single-resource MVP).

## Import semantics

* One transaction per import: any failure rolls everything back.
* Re-import never overwrites `team_approved`; it resets it to FALSE if a product stops being `verified`.
* A row whose `(brand, model, variant)` matches a *different* existing `product_id` is rejected.
* Booked demo slots keep `status='booked'` when the fixture is re-imported.

## What the database deliberately does NOT enforce (the Phase D booking tool must)

These rules need a transaction or business context, so they live in the tool, not in constraints:

* the claimed slot must currently be `free` (guarded `UPDATE ... WHERE status='free'`, proceed only if one row changed);
* the service must be `is_active` and the slot must not be `blocked` or in the past;
* the session must not be expired;
* a request needs `product_id` **or** `device_description` (enforced today by `RepairRequestCreate`; MySQL cannot add this
  CHECK because `product_id` is an FK column with `ON UPDATE CASCADE`);
* the schema uses `CREATE TABLE IF NOT EXISTS` and there are no migrations yet: constraints added later do not reach an
  existing database, so recreate dev databases when pulling schema changes.

## Open items for the team

* All 40 rows have an empty `reviewed_by`, so no product is customer-visible until someone runs the review step.
* The 10 candidates (all laptops; 3 without price, 1 with unconfirmed currency, 5 without manufacturer URL)
  cannot be approved: DB constraint + `approve_product` both refuse.
* `data/demo/*.csv` values are invented placeholders; adjust to taste.
* **No API contracts exist yet** (no FastAPI app, response models or endpoint/tool specs); see the Pydantic write payloads only.
* The booking tool itself (Phase D) is not implemented; tests only verify the schema supports the guarded-UPDATE
  pattern (one winner under 8 concurrent claims, idempotent retry, no double booking).
