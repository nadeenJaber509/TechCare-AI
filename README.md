# TechCare AI

**Bilingual Voice & Text Sales and Customer Support Agent for an Electronics Store**

> **Project status:** Planning & initial setup  
> **Training:** ProGineer Technologies — AI Training Program  
> **Project duration:** 6 weeks · 18 project workdays  
> **Scope:** One fictional electronics store using synthetic business data

TechCare AI is a proposed AI-powered customer support prototype that will allow customers to interact with a fictional electronics store through **text chat** or a **simulated voice call in the browser**. Both interfaces will use the **same AI agent and backend** to answer questions, retrieve store knowledge, search the product catalog, and handle confirmed repair requests.

The goal is to build and evaluate an **end-to-end training prototype**, not a live telephone service or a production e-commerce platform.

## Key capabilities (planned MVP)

- **Text chatbot:** Multi-turn customer conversations with session context.
- **Browser-based voice assistant:** Push-to-talk audio via Speech-to-Text (STT) → AI agent → Text-to-Speech (TTS), with a text fallback.
- **Product lookup:** Search a seeded catalog by brand, category, model, specifications, and budget; check prices and stock via validated database tools.
- **RAG knowledge retrieval:** Answer questions about fictional store policies, FAQs, warranties, and service rules using source-linked passages.
- **Repair requests:** Check available slots, collect necessary details, request explicit confirmation, and persist the request safely.
- **Staff view:** Review repair requests, unresolved support tickets, and concise session summaries.
- **Evaluation:** Test retrieval accuracy, factual correctness, tool use, speech quality, reliability, and latency.

### Out of scope for the six-week MVP

Real incoming telephone calls (including Twilio/PSTN), full e-commerce checkout, multi-store SaaS, training a foundation model from scratch, and a full CRM are **not** part of the planned MVP. Product reservations, advanced comparisons, and real-time interruption handling are optional stretch goals.

## Proposed architecture

```mermaid
flowchart TD
    A[Text Chat] --> C[FastAPI Backend]
    B[Browser Voice: STT / TTS] --> C
    C --> D[LangGraph AI Agent]
    D --> E[RAG Retrieval]
    D --> F[Validated Business Tools]
    E --> G[Vector Index: Policies & FAQs]
    F --> H[(MySQL: Catalog, Stock & Repairs)]
    D --> I[Grounded Response]
    I --> A
    I --> B
```

**Source-of-truth rule:** Product prices, stock levels, and available repair slots come from database tools, **not generated guesses**. Warranty and policy answers must be grounded in the approved knowledge base. Write actions require validation and explicit user confirmation.

## Proposed tech stack

| Layer | Proposed technology |
| --- | --- |
| Language | Python |
| Backend and validation | FastAPI + Pydantic |
| Agent orchestration | LangGraph |
| LLM | Groq-hosted model (to be validated) |
| Structured data | MySQL |
| RAG | Multilingual embeddings + Chroma or FAISS |
| Voice | STT + TTS providers, selected after feasibility tests |
| Frontend | React/Next.js or a minimal Streamlit interface |
| Testing and tracing | pytest; LangSmith optional |

> Technology and provider choices are provisional until initial feasibility tests, particularly for Arabic/English speech quality, tool calling, latency, and cost.

## Data strategy

The prototype will use **one fictional store**, with real-world-inspired electronics models where licensing and source verification permit, but **synthetic prices, inventory, customers, and bookings**.

| Data asset | Initial plan | Use |
| --- | --- | --- |
| Product catalog | ~20–30 curated electronics products | MySQL product search and factual responses |
| Store knowledge | ~10–20 FAQ, warranty, and service-policy passages | RAG retrieval and citations |
| Repair availability | Synthetic appointment slots | Booking workflow and edge-case testing |
| Evaluation utterances | ~60–100 Arabic/English annotated examples | Intent, factual, tool, and speech evaluation |
| Speech resources | Common Voice Arabic (candidate) plus consented task-specific recordings | ASR testing; not assumed to cover Palestinian Arabic |

Data provenance and licensing will be documented in [`docs/data-sources.md`](docs/data-sources.md). No real customer personal information is required.

## Six-week roadmap

| Week | Focus | Milestone |
| --- | --- | --- |
| **1** | Requirements, architecture, dataset planning, speech feasibility | Approved scope and initial STT/TTS experiment |
| **2** | MySQL schema, FastAPI, validated business tools | Seeded database and tested business API |
| **3** | LangGraph agent, Groq integration, text UI | End-to-end text agent with confirmed repair flow |
| **4** | RAG, embeddings, citations, safe fallback | Tested warranty/FAQ retrieval |
| **5** | Browser voice, Arabic/English scenarios | Voice input and output through the shared agent |
| **6** | Staff view, QA, evaluation, deployment and docs | Mentor-accessible demonstration and evaluation report |

**Working cadence:** Two on-site training days and one independent project day per week. Weekly scope may be adjusted based on results from early voice and agent tests.

## Quality and evaluation

The team plans to assess:

- **RAG:** Recall@3 for annotated FAQ/warranty queries; citation correctness.
- **Structured facts:** Exact match of retrieved prices and stock against seeded MySQL records.
- **Business actions:** Correct confirmed repair requests, no unconfirmed writes, and duplicate prevention.
- **Speech:** Word/character error rates on curated Arabic/English utterances, and response latency.
- **Reliability:** Missing information, unavailable products or slots, API failures, prompt injection, and recovery paths.

Proposed project targets are **goals, not achieved results**. The baseline evaluation will inform any adjustments.

## Repository organization

The repository is being initialized. Planned organization:

```text
TechCare-AI/
├── README.md
├── docs/
│   ├── TechCare_AI_Project_Proposal.pdf
│   ├── data-sources.md
│   └── architecture/                 # planned
├── data/                             # planned
│   ├── catalog/
│   ├── knowledge_base/
│   └── evaluation/
├── backend/                          # planned
├── frontend/                         # planned
└── tests/                            # planned
```

## Getting started

**Implementation is not available yet.** The project is currently in the planning and repository-setup stage. Installation commands and runnable examples will be added as the backend and frontend are created.

To get a local copy of the planning repository:

```bash
git clone https://github.com/nadeenJaber509/TechCare-AI.git
cd TechCare-AI
```

Do not commit `.env` files, API keys, or private voice recordings. Once the application is implemented, this section will include its tested Python environment, database setup, and run commands.

## Project proposal

See [TechCare AI Project Proposal](docs/TechCare_AI_Project_Proposal_Final.pdf) for the approved *proposed* scope, architecture, milestones, and evaluation plan.

## Team and contributions

Developed as a collaborative AI training project at **ProGineer Technologies**. Team members will contribute through feature branches, pull requests, and code review.

---

*TechCare AI is an educational prototype for a fictional electronics store. It does not represent a live business, real inventory, or an operational telephone service.*
