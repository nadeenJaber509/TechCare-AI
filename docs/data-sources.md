# TechCare AI — Data Sources & Collection Plan

> **Status:** Planning — data not yet collected  
> **Project:** One fictional electronics store in Palestine  
> **Scope:** Six-week MVP (18 planned working days)  
> **Last reviewed:** 2026-11-26

## 1. Data Collection Principles

- **Real products, fictional store:** Select recognizable product models listed by Palestine-based retailers. TechCare is a fictional store; a local listing indicates that a product was advertised, **not** that it is currently in stock.
- **Traceable facts:** Verify exact model-level specifications using manufacturer documentation whenever possible. Record the product-page URL, model/SKU, verification date, and status.
- **Synthetic transactions:** Demo prices (ILS), stock counts, repair slots, bookings, tickets, customers, and store policies are synthetic—not live retailer data.
- **Respect usage rights:** Use retailer listings for manual research and attribution. Do not bulk scrape or republish retailer photos, descriptions, or pricing unless permitted by the website's terms and applicable permissions. Use original visuals or properly licensed assets.
- **Separate sources of truth:** MySQL stores structured, changeable facts. RAG indexes curated text, such as store warranties, FAQs, repair rules, and return policies. Never allow the LLM to invent prices, quantities, or available repair slots.
- **Independent evaluation:** Keep evaluation cases separate from prompts and any examples used for tuning.

## 2. Planned Datasets

| Dataset | Initial target | Origin | Storage | Status |
|---|---|---|---|---|
| Product catalog | 10 verified records → **40 total** | Manually curated from local retailer listings and manufacturer specifications | MySQL / CSV seed | Not started |
| Demo prices and stock | One price and quantity per product | Synthetic; generated and manually reviewed | MySQL | Not started |
| Knowledge-base passages | 10–20 | Team-authored fictional TechCare policies, FAQs, and repair documents | Markdown → vector index | Not started |
| Repair slots and requests | Seeded slots + scripted scenarios | Synthetic | MySQL | Not started |
| Conversational test cases | 60–100 Arabic/English utterances | Team-authored and reviewed; varied intents and code-switching | JSON / CSV | Not started |
| Speech samples | Small consented domain-specific set + optional public benchmark | Team recordings / Common Voice Arabic | Private evaluation assets | Not started |

## 3. Product Discovery & Verification

### 3.1 Local retailers — model discovery only

| Retailer | Website | Purpose |
|---|---|---|
| Blue Tech | https://www.bluetech.ps/ | Discover locally listed electronics models |
| Cobra Shop | https://www.cobrashop.ps/shop/category/pc-world/laptops | Discover laptop models |
| BCI Tech Palestine | https://ps.bcitechstore.com/ | Discover locally listed electronics models |
| Office One | https://www.officeone.ps/t-en | Discover candidate products |

### 3.2 Manufacturer specification sources

- **Lenovo:** [PSREF](https://psref.lenovo.com/).
- **HP, Dell, Samsung, Apple, and others:** Use the matching official specification page for the **exact model/SKU**.

> **Usage note:** These are starting points for manual research—not permission to scrape or proof of current inventory. Check reuse rights before publishing third-party materials.

### 3.3 Target catalog: 40 products

| Category | Target count |
|---|---:|
| Laptops | 16 |
| Smartphones | 10 |
| Tablets | 6 |
| Accessories | 8 |
| **Total** | **40** |

### 3.4 Product record acceptance checklist

- [ ] Brand, product name, category, and exact model are identifiable.
- [ ] Local listing URL and verification date are recorded.
- [ ] Core specifications are supported by the manufacturer where available.
- [ ] Missing specifications are marked **unknown**, never guessed.
- [ ] `demo_price_ils` and `demo_stock_quantity` are clearly synthetic.
- [ ] Source/license notes and reviewer initials are recorded.

## 4. Product Catalog Fields

| Field | Format / example | Required? |
|---|---|---|
| `product_id` | Internal ID, e.g., `LAP-001` | Yes |
| `category` | `laptop`, `smartphone`, `tablet`, `accessory` | Yes |
| `brand` | Manufacturer name | Yes |
| `model` | Exact model and variant, where applicable | Yes |
| `display_name` | Customer-facing product name | Yes |
| `cpu` | Verified CPU, if applicable | No |
| `ram_gb` | Numeric memory capacity, if applicable | No |
| `storage_gb` | Numeric storage, if applicable | No |
| `other_specs` | JSON of verified category-specific attributes | No |
| `demo_price_ils` | Positive synthetic price | Yes |
| `demo_stock_quantity` | Non-negative synthetic quantity | Yes |
| `local_listing_url` | Evidence of local listing | Yes |
| `manufacturer_spec_url` | Official specification source | When available |
| `checked_on` | ISO date: `YYYY-MM-DD` | Yes |
| `verification_status` | `candidate`, `verified`, `rejected` | Yes |
| `usage_notes` | Permissions, attribution, missing values | Yes |

## 5. RAG Knowledge Base

All documents below describe **fictional TechCare store policies**, not official manufacturer policies.

| File | Planned content |
|---|---|
| `store_faq.md` | Fictional opening hours, delivery area, contact methods, payment options |
| `warranty_policy.md` | Fictional warranty terms, eligibility, exclusions, policy version |
| `returns_policy.md` | Fictional exchange and return procedures |
| `repair_services.md` | Supported services, booking process, service disclaimer |
| `safe_troubleshooting.md` | Limited low-risk guidance and escalation triggers |

Each indexed passage should carry:

- `source_id`
- `title`
- `version`
- `last_updated`
- `content`
- `applicable_product_category` (when relevant)

> Warranty answers must refer to TechCare's fictional store policies and must not be presented as official manufacturer promises.

## 6. Speech & AI Evaluation Data

### 6.1 Candidate speech sources

- [Mozilla Common Voice Arabic](https://commonvoice.mozilla.org/ar/datasets) — verify dataset version and license before use.
- [Partner-proposed Common Voice 18 Arabic mirror](https://huggingface.co/datasets/MohamedRashad/common-voice-18-arabic) — independently verify its dataset card, version, and permitted reuse.

### 6.2 Project-specific validation set

Prepare a smaller collection covering:

- Palestinian Arabic and Modern Standard Arabic.
- English and Arabic–English code-switched device terms.
- Incomplete customer requests and changing intent.
- Ambiguous or mispronounced model names.
- Product queries, warranty questions, and repair booking scenarios.

Obtain consent for voluntary voice recordings. **Do not upload raw private recordings or personal contact information to this public repository.**

### 6.3 Evaluation labels

Each test case should include:

`utterance`, `language`, `intent`, `expected_tool`, `expected_facts`, `expected_confirmation`, `expected_outcome`.

### 6.4 Proposed metrics

| Component | Metric / validation |
|---|---|
| Speech-to-Text | Word Error Rate (WER), Character Error Rate (CER) |
| RAG retrieval | Recall@3 |
| Product and inventory answers | Exact fact checks against MySQL |
| Booking and tool calls | Success rate, confirmation and duplicate-prevention checks |

## 7. Collection Workflow & Peer Review

1. A team member proposes a product in the staging CSV with a local listing URL.
2. The team member finds an exact model/SKU specification source from the manufacturer, where available.
3. Another team member verifies important specifications and source provenance.
4. The team assigns an internal ID and clearly labeled synthetic price and stock quantity.
5. Only **verified** records are imported into MySQL.
6. Updates to policy text or inventory seed data receive review and are tracked in Git.

## 8. Week 1 Completion Gates

- [ ] Agree on catalog categories and required fields.
- [ ] Collect the first 10 candidate products with URLs and verification dates.
- [ ] Verify at least 5 exact models; document uncertainty for remaining candidates.
- [ ] Draft initial warranty and repair policy outlines.
- [ ] Design the initial MySQL entities and their main relationships.
- [ ] Run an early Arabic STT/TTS proof of concept (separate from catalog collection).
- [ ] Decide whether third-party product images can legally be used; otherwise use original or permitted placeholder graphics.

## 9. Planned Repository Locations

```text
data/
├── catalog/
│   └── products_seed.csv
├── knowledge_base/
│   ├── store_faq.md
│   ├── warranty_policy.md
│   ├── returns_policy.md
│   ├── repair_services.md
│   └── safe_troubleshooting.md
└── evaluation/
    └── scenarios.csv
```

> **Repository security:** Do not commit private voice samples, credentials, secrets, or `.env` files to the public repository. Commit only safe templates such as `.env.example` with placeholder values.
