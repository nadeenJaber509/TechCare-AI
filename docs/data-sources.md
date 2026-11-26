
# TechCare AI — Data Sources & Collection Plan

> **Status:** Versioned research dataset: 40 collected, 30 source-checked, 10 candidates; no human review. Not a production seed.
> **Project:** One fictional electronics store serving customers in Palestine
> **Scope:** Six-week MVP (18 planned working days)
> **Team:** 3 members
> **Last reviewed:** 2026-11-26
> **Catalog target:** 40 real, locally advertised product variants across 4 categories

## 1. Agreed Data Principles

- **Real products, fictional store:** Use real device models and exact variants advertised by Palestine-based retailers. A listing proves an item was advertised, **not** that it is currently available.
- **Real, source-linked prices:** Capture **actual advertised retailer prices** only when visible. Store the amount, displayed symbol, confirmed currency where known, retailer, URL, and observation date. An unconfirmed currency stays blank and cannot be used for currency-specific comparisons. Do not fabricate missing prices or silently convert currency.
- **No claim of TechCare inventory or pricing:** The fictional TechCare store has no live retail feed. Label collected prices as **retailer reference prices**, not guaranteed TechCare offers. Retailer availability labels are not TechCare stock counts.
- **Verified specifications:** Match CPU, RAM, storage, and other attributes to the **exact model/SKU/variant**, preferably through official manufacturer documentation. Unknown fields remain blank or `unknown`.
- **Separate data sources:** MySQL will hold structured catalog facts and clearly identified demo business operations; RAG will hold approved fictional TechCare policy documents.
- **Respect permissions:** Use public listings as research evidence. Do not bulk scrape or republish retailer images, descriptions, or pricing without checking applicable site terms and permissions. Preserve provenance and attribution.
- **Independent evaluation:** Keep final test cases separate from prompt examples and development/tuning cases.
- **Never invent facts:** Neither the collection process nor the agent may invent specifications, prices, inventory quantities, repair-slot availability, or warranty terms.

## 2. Datasets and Current Progress

| Dataset | Target / approach | Source | Storage | Status |
| --- | --- | --- | --- | --- |
| Product catalog | **40 distinct product variants** | Palestine-based retailer listings + matching official specifications | `data/catalog/products_candidates.csv`, `data/catalog/products_verified.csv` | **40 candidates, 30 source-checked verified, 10 unresolved laptops** on 2026-11-26; all pending second team member review |
| Retailer reference prices | Actual advertised prices **where verifiable** | Individual retailer product pages | Catalog provenance fields | Partial; missing or conflicting values remain unknown |
| TechCare demo stock | Clearly labeled synthetic quantities, if needed for agent testing | Team-designed fictional scenario | Future MySQL seed | Not started; **never** inferred from retailer labels |
| RAG knowledge base | Initially **10–20 passages** | Team-authored fictional FAQ, warranty, returns and repair policies | Markdown → vector index | Not started |
| Repair services, slots and requests | Fictional/demo test records | Team-defined scenarios | MySQL | Not started |
| Conversational evaluations | **Final number TBD** | Team-authored Arabic, English, Palestinian Arabic and code-switched scenarios | JSON / CSV | Not started |
| Voice samples | **Final number TBD** after early feasibility test | Consented recordings; optional properly licensed public benchmark | Private evaluation assets | Not started |

### Current Codex collection snapshot

As checked by Codex on **2026-11-26**:

| Category | Target | Candidates collected | Verified | Still to discover |
| --- | ---: | ---: | ---: | ---: |
| Laptops | 16 | 16 | 6 | 0 |
| Smartphones | 10 | 10 | 10 | 0 |
| Tablets | 6 | 6 | 6 | 0 |
| Accessories | 8 | 8 | 8 | 0 |
| **Total** | **40** | **40** | **30 across all categories** | **0** |

**Interpretation:** The candidate mix is filled, but **10 laptops remain unresolved**. All 30 source-checked records still need a second team member's review before trusted import. Thirty-seven candidate records have a visible individual-page numeric price: **34 with confirmed ILS and three with unconfirmed currency**; three have no supported price. Cached pages make current price and inventory uncertain. Structural tests pass for this research snapshot and report its incomplete status; passing tests do not imply that all 40 records are verified, peer approved, or that website claims are true. These changes are uncommitted and unpushed.

See [`catalog-verification-report.md`](catalog-verification-report.md) for per-product evidence, blockers, and verification decisions.

## 3. Product Discovery & Verification

### 3.1 Palestinian retailer sources

| Retailer | Website | Purpose |
| --- | --- | --- |
| Blue Tech | https://www.bluetech.ps/ | Local model discovery and dated advertised prices |
| Cobra Shop | https://www.cobrashop.ps/shop/category/pc-world/laptops | Laptop discovery and price observations |
| BCI Tech Palestine | https://ps.bcitechstore.com/ | Electronic products and local listing evidence |
| Office One | https://www.officeone.ps/t-en | Additional candidate models |
| AtoZ / Abu Zahra Electronics | https://www.atoz.ps/ | Additional products, including accessories; verify exact item and access |

**Collection limitations:** some Blue Tech individual pages returned 502, although search-indexed copies of the exact pages exposed dated listing content. The older Office One HP 250R URL returned a cache miss, while further exact-model laptop pages were accessible. BCI individual pages returned 403 and were not bypassed. The AtoZ charger-kit page was accessible, but showed no individual-page price and the exact manufacturer's bundle was not confirmed; that candidate was replaced by an evidenced accessory. Three [Cobra Shop product pages](https://www.cobrashop.ps/product/lenovo-ideapad-5-14ial10) show `$` but the site's [FAQ](https://www.cobrashop.ps/faqs) does not define product-price currency; their ISO currency fields are blank and marked unconfirmed. Returned retailer content can be months old; observation dates do not certify current prices or stock. The ASUS UX3405CA-U7512 announcements differ on touch capability, so that priced product remains a candidate.

### 3.2 Manufacturer references

- Lenovo: [PSREF](https://psref.lenovo.com/).
- For HP, Dell, Samsung, Apple, and other brands, use a matching official **model/SKU/variant** specification page.
- A generic driver page or brand-family page **does not establish** the specifications of a particular retail configuration.

### 3.3 Agreed product mix

| Category | Records |
| --- | ---: |
| Laptops | **16** |
| Smartphones | **10** |
| Tablets | **6** |
| Accessories | **8** |
| **Total** | **40** |

Include meaningful variants (e.g., 128 GB vs. 256 GB) where separately evidenced. Record a `model_group_id` to relate variants, without confusing their SKU, specs, or price.

### 3.4 Source-check criteria for `verified`

- [ ] Specific brand, category, product name, and model/variant are identifiable.
- [ ] Direct local retailer listing URL and check date are recorded.
- [ ] Core specifications are matched to the exact version using an authoritative source where available.
- [ ] An independently visible individual-listing reference price has amount, displayed symbol where needed, confirmed currency only when supportable, retailer, URL, and observation date.
- [ ] Conflicting prices or specifications are documented; no unsupported values are selected.
- [ ] Missing optional fields are blank/unknown, not fabricated.
- [ ] Usage rights/attribution limitations are noted.
- [ ] The record passes schema checks. Peer approval is separately recorded in `reviewed_by` before trusted import.

**Verification labels:** `candidate` = discovered but not fully supported; `verified` = exact-variant manufacturer evidence and individual-page displayed price source checked by Codex; `rejected` = unsuitable or contradicted. `verified` is **not** human approved or a production seed label. A missing price keeps a row as candidate. Currency uncertainty is separate: two source-checked Cobra products have a displayed numeric price but no confirmed ISO currency. `reviewed_by` stays blank until independent team approval.

## 4. Catalog Field Specification

| Field | Meaning | Requirement |
| --- | --- | --- |
| `product_id` | Internal stable identifier (`LAP-001`, etc.) | Required |
| `model_group_id` | Groups variants of one model | Recommended |
| `category` | `laptop`, `smartphone`, `tablet`, `accessory` | Required |
| `brand`, `model`, `display_name` | Exact product and customer-facing name | Required |
| `variant` | Retailer-advertised configuration or manufacturer SKU; candidate descriptions can remain provisional | Required; exact for verified |
| `cpu`, `ram_gb`, `storage_gb` | Verified specs where applicable | Optional; no guessing |
| `other_specs` | Verified category-dependent JSON | Optional |
| `listed_price`, `listed_currency` | Observed numeric retailer price; ISO currency only when confirmed | Amount if visible; currency blank when unconfirmed |
| `listed_price_display`, `currency_status` | Raw displayed amount and symbol for uncertain cases; `confirmed`, `unconfirmed`, or `not_applicable` | Unconfirmed prices must be excluded from currency-specific comparison, conversion, filtering and totals |
| `retailer_name`, `local_listing_url` | Source of product and price | Required |
| `price_checked_on` | Date price was observed in returned retailer evidence; cache age is noted separately | Required if price present |
| `source_stock_label` | Retailer's published availability wording | Optional; **not** TechCare stock |
| `manufacturer_spec_url` | Exact official specification source | Where available |
| `checked_on` | Listing review date (`YYYY-MM-DD`) | Required |
| `verification_status` | `candidate`, `verified`, `rejected` | Required |
| `usage_notes`, `reviewed_by` | Source limitations, rights, human review | Notes required; reviewer remains blank until second team member approval |

Use consistent column names across the final CSV, Pydantic contracts, ingestion scripts, tests and MySQL schema. If Codex's current CSV uses different headers, **map them deliberately rather than silently changing or losing data**.

## 5. RAG Knowledge Base

Policies will be **fictional TechCare rules**, not claims about real retailers or manufacturers.

| File | Planned content |
| --- | --- |
| `store_faq.md` | Fictional store hours, delivery areas, communication and payment information |
| `warranty_policy.md` | TechCare demo warranty terms, eligibility, exclusions and version |
| `returns_policy.md` | Fictional returns and exchange rules |
| `repair_services.md` | Supported services and explicit-confirmation booking flow |
| `safe_troubleshooting.md` | Low-risk advice and escalation triggers |

Every indexed passage should include `source_id`, `title`, `version`, `last_updated`, `content` and, where relevant, `applicable_product_category`. A warranty answer must cite the approved policy passage; do not imply it is an official manufacturer warranty.

## 6. Speech & AI Evaluation Data

**Sample and scenario counts are open decisions**, not current commitments. First run an early STT/TTS feasibility test with consented examples of Palestinian Arabic, English, mixed-language device names, numbers, ambiguous variants, warranty questions and booking requests.

Possible public benchmarks:

- [Mozilla Common Voice Arabic](https://commonvoice.mozilla.org/ar/datasets) — verify version, dialect suitability and license.
- [Common Voice 18 Arabic mirror](https://huggingface.co/datasets/MohamedRashad/common-voice-18-arabic) — independently verify the dataset card and reuse terms.

Suggested scenario fields: `utterance`, `language`, `intent`, `expected_tool`, `expected_facts`, `expected_confirmation`, `expected_outcome`. Track exact product/SKU correctness, factual agreement with catalog sources, RAG Recall@3/citations, booking safety, and STT WER/CER plus product-name and number recognition.

**Privacy:** Obtain consent for voluntary recordings; keep private raw audio and personal contact details out of the public repository. Do not assume a public speech benchmark represents Palestinian colloquial speech.

## 7. Collection Workflow & Three-Person Peer Review

1. **Discover:** One team member records the product and direct Palestinian retailer page in `products_candidates.csv`.
2. **Verify:** A team member matches the exact configuration to official specifications and records a dated advertised price only when visible.
3. **Review:** Another team member checks provenance, ambiguity, pricing, and missing fields before approval.
4. **Classify:** Keep unresolved entries as `candidate`; export evidence-backed entries to `products_verified.csv`.
5. **Import:** Use only approved records as trusted catalog facts; any demo stock, booking, and policy data must remain explicitly fictional and separately identified.
6. **Test and version:** Run schema/data-quality checks, retain a verification report, and review changes through Git before merging.

Workstreams can be split into **AI/RAG/evaluation**, **backend/database/actions**, and **frontend/voice/integration**, while catalog verification is shared by all three members.

## 8. Week 1 Checklist

- [x] Agree target: **40 real product variants / 4 categories**.
- [x] Agree that advertised prices must be **real, dated and sourced**, not dummy values.
- [x] Collect **at least 10 product candidates** (40 collected).
- [x] Reach **at least 5 source-checked verified models** (30 source-checked; peer review still pending).
- [ ] Have a second team member review all 30 source-checked entries and the verification report.
- [x] Expand candidate catalog to **40**, preserving the 16/10/6/8 distribution.
- [ ] Resolve SKU/spec conflicts and missing or inaccessible retailer pages where possible.
- [ ] Draft TechCare warranty and repair policy outlines.
- [ ] Design initial MySQL entities, relationships and source-of-truth boundaries.
- [ ] Run an Arabic STT/TTS proof of concept and document results.
- [ ] Confirm product image/text reuse permissions or use original/licensed visuals.

## 9. Repository Locations

```text
TechCare-AI/
├── README.md
├── docs/
│   ├── data-sources.md
│   ├── catalog-verification-report.md   # produced locally by Codex; review before commit
│   └── TechCare_AI_Project_Proposal_Final.pdf
├── data/
│   ├── catalog/
│   │   ├── products_candidates.csv
│   │   └── products_verified.csv
│   ├── knowledge_base/
│   │   ├── store_faq.md
│   │   ├── warranty_policy.md
│   │   ├── returns_policy.md
│   │   ├── repair_services.md
│   │   └── safe_troubleshooting.md
│   └── evaluation/
│       └── scenarios.csv
└── tests/
```

Some files and folders above are **planned** rather than already committed. Check Codex's local changes before staging; do not mistake untracked files for pushed work.

> **Repository security:** Do not commit private voice recordings, credentials, API keys, passwords or `.env` files to the public repository. Only commit safe templates such as `.env.example` with no secrets.
