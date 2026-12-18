
# TechCare AI

**Bilingual AI Sales & Customer Support Assistant — Text + Browser Voice for a Fictional Electronics Store**

> **Status:** Local Streamlit text-chat prototype with MySQL conversation history. Catalog and pricing still require separate human approvals.

## Conversation memory demo

The dashboard stores each text exchange in the existing `sessions` and `messages` tables. `sessions.session_id` identifies one conversation; `messages.session_id` links ordered user and assistant messages to it. Repair requests, support tickets, and agent events remain separate records. Every conversation read and write checks the owner hash. Legacy sessions with no owner hash cannot be opened in chat.

For an existing database, review and apply `backend/db/migrations/003_conversation_memory.sql` manually using your normal MySQL migration process. Do not apply it to `techcare_demo` automatically. New disposable databases receive the columns through `backend/db/schema.sql`. No existing data is dropped.

Start the app from the repository root after setting `TECHCARE_DATABASE_URL` and `GROQ_API_KEY` in your local environment or existing `.env`:

```bash
.venv/bin/streamlit run chat_app.py
```

Open the app, send a message, choose **New Chat**, and send another message. Both conversations appear in the sidebar. Click the first title to resume it; product cards and follow-up comparisons read current approved product records. A New Chat with no user message is intentionally not a database conversation.

### Durable ownership with OIDC

For refresh and browser reopening, set `TECHCARE_AUTH_MODE=oidc`, configure an actual OIDC provider for Streamlit's built-in `st.login`, and set a stable `TECHCARE_OWNER_SECRET` of at least 32 bytes. Install the updated `requirements.txt`. Put the OIDC client settings in Streamlit secrets management, for example `.streamlit/secrets.toml` locally (keep that file out of version control):

```toml
[auth]
redirect_uri = "https://your-app.example/oauth2callback"
cookie_secret = "a separate strong random secret"
client_id = "from your OIDC provider"
client_secret = "from your OIDC provider"
server_metadata_url = "https://your-provider.example/.well-known/openid-configuration"
```

Register the callback URL with the provider. The app requires sign-in in this mode. It uses Streamlit's verified `iss` and `sub` claims, checks the identity token expiry on each rerun, and derives a stable owner with HMAC. It never uses email or the Streamlit session ID as identity. Streamlit manages the browser identity cookie; the app does not expose its value. A changed owner derivation secret changes ownership, so retain it securely. OIDC setup and provider credentials are not included in this repository, so browser recovery is unavailable until they are configured. After the cookie expires or the identity token expires, the customer must sign in again with the same provider account. Streamlit's identity cookie expires after 30 days if the user does not log out.

Without OIDC configuration, the default `demo` mode keeps a random owner token only in Streamlit session state. It survives ordinary reruns, but refreshing or reopening may create a new owner. Saved rows then remain in MySQL but are inaccessible to the new token. This is deliberate isolation; it cannot be fixed by listing all conversations or assigning an old owner hash to a new visitor. Existing anonymous conversations cannot be attached to an OIDC account after their original token is lost. Do not use demo mode for customer identities or sensitive conversations.

Only chat turns are persisted. Booking and ticket form contact fields and their confirmation messages remain in their existing workflows and are not copied into chat messages. Conversation titles use a topic derived from the first message without copying its text. Past product replies may be stale; approved cards and follow-up facts are fetched again. The UI loads the latest 100 messages for responsiveness and pages through conversations 50 at a time.
> **Training:** ProGineer Technologies — AI Training Program  
> **Team:** 3 members  
> **Timeline:** 6 weeks · 18 planned project workdays (2 on-site + 1 independent day/week)  
> **Last updated:** 2026-11-26

TechCare AI is an end-to-end training prototype for **one fictional electronics store serving customers in Palestine**. Customers will be able to ask questions through **text chat** or a **push-to-talk voice interface in the browser**, using the **same AI agent and backend** for both channels.

The assistant is planned to help customers find electronics, distinguish between product variants, retrieve store policies with citations, and submit repair bookings **only after explicit confirmation**. The team will evaluate how reliably it performs these actions in Arabic, English, and mixed-language requests.

**This is not a real retailer, a live telephone service, or a production e-commerce platform.**

## Contents

- [Project goals](#project-goals)
- [MVP scope](#mvp-scope)
- [System architecture](#system-architecture)
- [Data strategy](#data-strategy)
- [Agent safety and reliability](#agent-safety-and-reliability)
- [Technology choices](#technology-choices)
- [Evaluation strategy](#evaluation-strategy)
- [Six-week roadmap](#six-week-roadmap)
- [Team collaboration](#team-collaboration)
- [Repository structure](#repository-structure)
- [Getting started](#getting-started)
- [Privacy, licensing and disclosure](#privacy-licensing-and-disclosure)
- [Open decisions](#open-decisions)
- [Documentation and references](#documentation-and-references)

## Project goals

1. Build a **shared AI core** for bilingual text and browser-based voice interactions.
2. Answer product questions using **verified catalog data**, not guessed specifications or prices.
3. Retrieve approved store FAQ, warranty, return and repair-policy passages using **RAG with source IDs**.
4. Support **safe repair-booking workflows** backed by validated database tools.
5. Produce a usable **staff-facing view** for repair requests, unresolved tickets and key interaction summaries.
6. Measure factual correctness, retrieval quality, business-action reliability and speech usability.

## MVP scope

The table below is the target scope. The local prototype covers text chat, product lookup, policy retrieval, confirmed repair booking, confirmed support tickets, and database-backed chat history within a live browser session. Voice, secure recovery after browser reopening, and production deployment are not implemented in this phase.

| Committed MVP | Optional if time allows | Out of scope |
| --- | --- | --- |
| Multi-turn Arabic/English text chat | Streaming speech and interruptions | Real telephone calls, Twilio or PSTN |
| Browser push-to-talk: STT → agent → TTS | Product reservations | Online checkout or payments |
| Product search, filters and variant clarification | Advanced product ranking/comparison | Multi-store SaaS or full CRM |
| Basic rule-based product suggestions grounded in catalog specs | RAG reranking and caching | Training an LLM from scratch |
| RAG answers for approved FAQ/warranty/return/repair documents | Extended analytics dashboard | Image-based hardware diagnosis |
| Repair-slot lookup and confirmed booking | Reschedule/cancel workflows | Autonomous technician dispatch |
| Human-handoff ticket and lightweight staff view | Rich reporting | Voice emotion detection |

**Fallback:** The text assistant must work independently if a speech provider is unavailable or unsuitable for Palestinian Arabic.

## System architecture

The input channels converge on one backend. **Structured, changing facts** come from database tools; **policy prose** comes from RAG. Agent output is checked before presentation.

```mermaid
flowchart TD
    TXT[Text Chat] --> N[Input Normalizer]
    MIC[Browser Microphone] --> STT[Speech-to-Text]
    STT --> N
    N --> API[FastAPI + LangGraph Agent]
    API <--> STATE[(Conversation State)]
    API --> DB[Validated Business Tools]
    DB --> MYSQL[(MySQL: Catalog, Reference Prices, Demo Stock, Repair Slots)]
    API --> RAG[RAG Retrieval]
    RAG --> VECTOR[(Vector Index: Approved Store Policies)]
    API --> HANDOFF[Staff Handoff Ticket]
    DB --> CHECK[Grounded Answer Checks]
    RAG --> CHECK
    CHECK --> TEXT[Text Response + Source IDs]
    TEXT --> CHAT[Customer UI]
    TEXT --> TTS[Text-to-Speech]
    TTS --> AUDIO[Browser Audio Reply]
    HANDOFF --> STAFF[Staff View]
```

### Core responsibilities

| Component | Planned responsibility |
| --- | --- |
| **Input normalizer** | Normalize Arabic-Indic digits, common Arabic spelling variants, and Arabic/English/Arabizi product aliases without changing model identifiers. |
| **Agent and router** | Maintain conversation context; direct clear database actions to validated tools and use the LLM where language understanding is needed. |
| **Catalog tools** | Retrieve exact product records, specs, variants, documented market prices and demo stock; never execute LLM-generated SQL. |
| **RAG** | Retrieve approved FAQ, warranty, return and repair passages with source IDs. |
| **Booking tools** | Check slot availability, collect minimal details, request confirmation, and write a booking transaction safely. |
| **Answer checks** | Verify factual claims against returned tools and retrieved policy sources; otherwise correct, qualify or decline the unsupported claim. |
| **Handoff and staff view** | Create a ticket for unresolved requests and show requests, status, summaries and diagnostic events. |
| **Speech adapters** | Swap STT/TTS providers without changing the business logic; show text even when audio fails. |

**Variants matter:** If a customer asks for a product with multiple storage/RAM variants, the agent must distinguish the exact SKUs rather than silently choosing one.

## Data strategy

### Confirmed catalog decisions

The team will assemble **40 real product listings or variants advertised by Palestine-based electronics retailers**, across exactly four categories:

| Category | Target records |
| --- | ---: |
| Laptops | **16** |
| Smartphones | **10** |
| Tablets | **6** |
| Accessories | **8** |
| **Total** | **40** |

**Real and verifiable:** Brand, model/variant, core specifications and locally advertised prices must come from traceable sources. For each record, preserve the **local retailer product URL, retailer name, currency, quoted price, check date, verification status**, and a manufacturer specification link where available. No missing spec or price may be fabricated.

**Price distinction:** A locally advertised price is preserved as a **dated retailer reference observation**, not a TechCare offer. The fictional TechCare store has a separate, independent ILS demo selling price per product. A proposed demo price may use only a confirmed ILS reference observation; it remains hidden until a named reviewer separately approves the price and the product is team-approved. USD, unconfirmed-currency, and missing reference amounts are never converted or used to propose an ILS price.

**Inventory distinction:** TechCare has no real inventory. Any stock quantity used to exercise search and booking logic is **clearly labeled demo/synthetic inventory**. A retailer listing does not establish live stock at either store.

**Other synthetic business data:** Repair slots, bookings, customers and TechCare-specific policy terms will be created for the fictional prototype. They are never presented as actual retailer records.

### Candidate product sources

- [Blue Tech](https://www.bluetech.ps/)
- [Cobra Shop](https://www.cobrashop.ps/shop/category/pc-world/laptops)
- [BCI Tech Palestine](https://ps.bcitechstore.com/)
- [Office One](https://www.officeone.ps/t-en)
- [AtoZ / Abu Zahra Electronics](https://www.atoz.ps/) — candidate source; product-page access must be checked
- Manufacturer documentation for each **exact model or variant**, such as [Lenovo PSREF](https://psref.lenovo.com/)

Retailer pages are **discovery and price-evidence sources**, not permission for bulk scraping, image reuse or redistribution. Document reuse rights and provide attribution where appropriate.

### Catalog design principles

Store products as structured records with identifiers and provenance. Candidate fields include:

- `product_id`, `model_group_id`, `category`, `brand`, `model`, `variant`, `display_name`
- `cpu`, `ram_gb`, `storage_gb`, category-specific `specs` (JSON), and aliases for search
- `reference_price`, `reference_currency`, `retailer_name`, `retailer_url`, `price_checked_on`
- `demo_stock_quantity`, explicitly flagged as synthetic
- `manufacturer_spec_url`, `verification_status`, `specs_checked_on`, `usage_notes`

Final schema and required fields will be agreed before import. **Only verified catalog records should become the trusted basis for agent answers.**

### RAG knowledge base

Plan approximately **10–20 curated passages** initially, with a `source_id`, title, version and update date. Planned files:

```text
data/knowledge_base/
├── store_faq.md
├── warranty_policy.md
├── returns_policy.md
├── repair_services.md
└── safe_troubleshooting.md
```

These are **fictional TechCare store policies** for the training scenario. They must not be represented as real manufacturer warranties or existing retailers' terms.

### Evaluation and voice data

- Arabic, English, Palestinian colloquial Arabic, mixed-language product names, numeric budgets and ambiguous variants will be represented in the test cases.
- **The final number of test scenarios is not yet decided.** Begin with a compact reviewed set, then expand once the API/tools and success criteria are stable.
- **The final number of recorded voice samples is not yet decided.** Start with a small consented STT/TTS feasibility set and use its results to determine the needed coverage.
- Public speech datasets (for example, Common Voice Arabic) may help as additional benchmarks, but **cannot replace testing the target dialect and product names**.
- Private recordings and contact details must not be committed to the public repository.

See [`docs/data-sources.md`](docs/data-sources.md) for detailed collection rules. **That document also needs to be updated to reflect real sourced prices instead of its earlier synthetic-price plan.**

## Agent safety and reliability

These are engineering requirements, to be validated with tests:

1. **No fabricated business facts:** Product specifications, retailer reference prices, demo stock and bookable slots come only from verified data or validated tool results.
2. **No arbitrary SQL from the LLM:** Business tools accept typed, validated arguments and perform parameterized queries.
3. **Grounded policy replies:** Warranty, returns and service claims cite approved RAG passage IDs; the agent abstains or escalates when sources are insufficient.
4. **Explicit booking confirmation:** Show the proposed device, issue, slot and contact details before any write. A change invalidates prior confirmation.
5. **Safe booking transactions:** Prevent double-booking through a guarded database update/transaction and prevent duplicate submissions with an idempotency key.
6. **Variant clarification:** Ask a targeted question when multiple SKUs match; do not attach a price to the wrong variant.
7. **Handoff on failure:** Provide a staff ticket path for unsupported requests, repeated ambiguity, failed tools or user requests for a human.
8. **Prompt-injection resilience:** Treat user text, transcripts, product descriptions and retrieved passages as untrusted inputs, not system instructions.
9. **Traceability:** Record tool outcomes, errors and latency without logging secrets or unnecessary personal data.

## Technology choices

| Layer | Planned choice | Decision state |
| --- | --- | --- |
| Language | Python | Agreed |
| Backend / validation | FastAPI + Pydantic | Agreed |
| Agent orchestration | LangGraph | Agreed |
| Structured data | MySQL | Agreed |
| RAG | Multilingual embeddings + Chroma (or equivalent vector store) | Planned; retrieval approach measured |
| LLM | Groq-hosted model or Gemini Flash | **Provider pending tool-call testing** |
| STT | Whisper-based baseline; evaluate suitable alternatives | **Pending Arabic/dialect testing** |
| TTS | Evaluate Arabic-capable provider(s) | **Pending listening/latency testing** |
| Frontend | Streamlit or React | **Team decision pending** |
| Testing | pytest, fake-provider tests, integration/evaluation suites | Planned |
| Observability | Internal event logs; optional LangSmith | Planned |

Provider availability, pricing, model limits and language support must be **checked at implementation time** rather than treated as permanent facts.

## Evaluation strategy

The team will test **system behavior**, not just whether responses sound plausible:

| Area | What to measure |
| --- | --- |
| **Product facts** | Correct SKU/variant, exact agreement with recorded reference-price data and demo inventory |
| **Recommendations** | Whether selected products meet the requested category, budget and verified specification constraints |
| **RAG** | Recall@3 and whether policy claims cite the correct passage; correct behavior on unanswerable questions |
| **Booking** | Confirmation before writes, correct slot selection, duplicate prevention and concurrent-booking safety |
| **Speech** | WER/CER on consented recordings, recognition of product names/numbers and end-to-end latency |
| **Robustness** | Missing prices/specs, unavailable slots, ambiguous requests, API errors, rate limits and prompt injection |
| **Usability** | Whether a tester can complete representative text and voice journeys |

A **small, independent test set** will be maintained apart from prompt examples. The team may compare a plain LLM, RAG-only, agent-with-tools, and the full validated system where feasible. **No accuracy targets or benchmark results are claimed as achieved.**

## Six-week roadmap

| Week | Focus | Intended outcome |
| --- | --- | --- |
| **1 — Define** | Consolidate decisions, verify catalog sources, draft schema/contracts, run early Arabic STT/TTS tests | Shared scope, data rules and evidence-based voice direction |
| **2 — Foundation** | Import verified product records, seed clearly labeled demo stock/repair slots, build MySQL tools and API tests | Queryable catalog and validated business actions |
| **3 — Agent + Text** | LangGraph orchestration, conversation state, variant clarification, safe booking and text UI | Tested end-to-end text scenario |
| **4 — RAG + Handoff** | Curate store-policy passages, retrieval/citations, abstention and staff tickets | Grounded policy answers and escalation |
| **5 — Voice + Integration** | Browser push-to-talk, STT/TTS integration, Arabic/English testing and text fallback | Same agent usable through voice and text |
| **6 — Validate + Deliver** | Staff view, regression tests, metrics, demo preparation, deployment/documentation as feasible | Reproducible mentor demo and evaluation report |

**Delivery principle:** Prioritize a reliable text/product/repair flow before advanced ranking, analytics or real-time voice effects. Scope and dates may be adjusted after Week 1 feasibility checks.

## Team collaboration

**Three team members** will collaborate across three workstreams. Owners are deliberately unassigned until the team agrees on responsibilities.

| Workstream | Primary responsibility | Owner |
| --- | --- | --- |
| **A — AI, RAG & evaluation** | Agent logic, retrieval, normalization, grounded answers and tests | TBD |
| **B — Backend, database & actions** | Schema, catalog ingest, business tools, booking integrity and backend APIs | TBD |
| **C — Frontend, voice & integration** | Chat UI, browser voice, provider adapters, usability and demo integration | TBD |

**Git workflow:** Implement features on short-lived branches, open pull requests, and review changes before merging to `main`. Shared contracts and data definitions should be agreed together. **A GitHub Project Board is not required.**

## Repository structure

The following is the **target structure**; some directories/files do not exist yet:

```text
TechCare-AI/
├── README.md
├── .gitignore
├── .env.example                 # planned: names only, no secrets
├── docs/
│   ├── TechCare_AI_Project_Proposal_Final.pdf
│   ├── data-sources.md
│   └── architecture/            # planned
├── data/
│   ├── catalog/                 # product candidates and verified seeds
│   ├── knowledge_base/          # fictional policies and FAQs
│   └── evaluation/              # test cases, no private recordings
├── backend/                     # FastAPI, agent, tools, RAG, speech
├── frontend/                    # browser chat and voice UI
├── scripts/                     # ingestion and demo setup
└── tests/                       # offline, integration and live tests
```

## Getting started

**The application is not runnable yet.** Until the first implementation milestone, the repository contains planning documents and evolving data assets.

```bash
git clone https://github.com/nadeenJaber509/TechCare-AI.git
cd TechCare-AI
```

Verified environment setup, database seeding and run commands will be documented **after they are implemented and tested**.

## Privacy, licensing and disclosure

- The assistant must clearly identify itself as **AI** to users.
- TechCare is fictional; **retailer reference prices are historical/source-linked observations**, not a real TechCare offer or live inventory promise.
- Use only permitted product imagery and text; record provenance and licensing before republication.
- Use consented test audio; keep private voice samples and personal data outside the public repository.
- Keep secrets in environment variables; commit `.env.example` **without values**, never `.env`, API keys or passwords.
- Avoid sending real personal recordings or customer details to external model providers without an appropriate privacy review and consent.

## Open decisions

| Topic | Current state |
| --- | --- |
| Catalog size/categories | **Agreed:** 40 records in 4 categories (16/10/6/8) |
| Product models | **Agreed:** real models advertised in Palestine; verified exact variants |
| Pricing | **Agreed:** real, cited, dated local retailer reference prices; never invented |
| Demo stock/repair data | **Agreed distinction:** fictional store operations require clearly labeled demo records |
| Team | **Agreed:** 3 members; role ownership still to be assigned |
| Test scenario count | **Open:** settle after test-plan design |
| Voice sample count | **Open:** settle after the initial STT feasibility experiment |
| LLM / STT / TTS | **Open:** compare relevant providers against task-specific checks |
| Frontend | **Open:** Streamlit vs React |

## Documentation and references

- [Data Sources & Collection Plan](docs/data-sources.md) — provenance, catalog acceptance checks and RAG/speech inputs; pricing wording requires the agreed update.
- [Project Proposal (PDF)](docs/TechCare_AI_Project_Proposal_Final.pdf) — original proposal; some scope/data targets predate the decisions in this README.
- [LangGraph documentation](https://docs.langchain.com/oss/python/langgraph/overview)
- [Groq speech-to-text documentation](https://console.groq.com/docs/speech-to-text)
- [Azure Speech language support](https://learn.microsoft.com/azure/ai-services/speech-service/language-support)
- [Mozilla Common Voice](https://commonvoice.mozilla.org/)
- [OWASP LLM guidance](https://genai.owasp.org/)

---

*TechCare AI is an educational training prototype. It does not represent an existing electronics store, real TechCare inventory, guaranteed retail prices or a live phone service.*
