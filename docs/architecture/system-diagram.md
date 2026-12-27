---
title: TechCare AI system diagram
date: 2026-12-27
status: draft
tags: [techcare, architecture, capstone]
---

# TechCare AI system diagram

One customer message goes through one agent. The agent never invents facts. Facts come from MySQL tools or from RAG with source IDs.

## Main flow

```mermaid
flowchart TD
    C[Customer] -->|text| CHAT[chat_app.py<br/>Streamlit chat]
    C -->|voice, push to talk| VP[voice_panel.py]
    VP -->|audio| STT[backend/voice/stt.py<br/>Groq Whisper]
    STT -->|editable transcript| CHAT

    CHAT --> AG[backend/agent/shop_agent.py<br/>LangGraph agent<br/>max 3 tool calls]
    AG <-->|tool calls| LLM[Groq LLM<br/>gpt-oss-120b]

    AG --> T1[products tool<br/>search_products]
    AG --> T2[policy tool<br/>retrieve_policy]
    AG --> T3[booking tool<br/>repair request]
    AG --> T4[tickets tool<br/>support ticket]

    T1 -->|validated SQL, no model SQL| DB[(MySQL 8.4<br/>techcare)]
    T3 -->|write only after confirm| DB
    T4 -->|write only after confirm| DB
    T2 --> VDB[(Chroma<br/>multilingual-e5-small)]
    KB[data/knowledge_base<br/>FAQ and policies] --> VDB

    AG -->|answer + source IDs| CHAT

    STAFF[staff_app.py<br/>Staff page] --> DB
```

## Safety rules in the flow

**Prices and stock:** only from the products tool. A guard blocks any price the tool did not return.

**Policy and warranty:** only from RAG. The answer must cite a source ID. Below similarity 0.80 the agent says it has no confirmed information.

**Writes:** only after the customer confirms on the review screen. The agent itself never writes.

**Duplicates:** each write carries an idempotency key. Same key twice gives one row.

**Double booking:** two layers. A row lock (`SELECT ... FOR UPDATE`) and a unique index on the active slot.

## Booking write

```mermaid
sequenceDiagram
    participant U as Customer
    participant A as Agent
    participant F as Review form
    participant B as booking tool
    participant D as MySQL

    U->>A: I want a repair
    A->>F: Collect details, show free slots
    F->>U: Review screen with idempotency key
    U->>F: Confirm
    F->>B: create_repair_request(key)
    B->>D: One transaction, lock slot
    D-->>B: Saved or slot taken
    B-->>U: Reference number or safe message
```

## What is not in the diagram

**Spoken replies (TTS):** not built. Voice is input only.

**Real phone calls, checkout, CRM:** out of scope.

## Files

| Part | File |
|---|---|
| Chat UI | `chat_app.py` |
| Voice UI | `voice_panel.py` |
| Speech to text | `backend/voice/stt.py` |
| Agent | `backend/agent/shop_agent.py` |
| Product search | `backend/tools/products.py` |
| RAG | `backend/rag/retriever.py` |
| Booking | `backend/tools/booking.py` |
| Tickets | `backend/tools/tickets.py` |
| Staff page | `staff_app.py`, `backend/tools/staff.py` |
| DB schema and migrations | `backend/db/` |
