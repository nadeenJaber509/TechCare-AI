# TechCare AI

A bilingual (Arabic/English) sales and support assistant for **one fictional electronics store**. Text chat plus voice input. Training prototype, not a real store.

> **Training:** ProGineer Technologies, AI Training Program, capstone project.
> **Team:** Sameh, Nadeen, Zainab.
> **Last updated:** 2026-12-27.

TechCare is fictional. Prices come from dated retailer observations. Stock is synthetic demo stock. Nothing here is a real offer.

## What works today

- **Text chat** in Arabic and English, with conversation history in MySQL.
- **Voice input.** Push to talk, speech to text with Groq Whisper, editable transcript, then the same agent. Replies are text only.
- **Product search** from validated database tools. Price and stock come from the database only.
- **Policy answers** (warranty, returns, repair, FAQ) from RAG, with source IDs.
- **Repair booking** after explicit confirmation. One booking per confirmation, no double booking.
- **Support tickets** after explicit confirmation.
- **Staff page** for bookings and tickets. Shared password, local use only.

## What is not built

- **Spoken replies (TTS).** Voice is input only.
- **Real phone calls, checkout, multi-store, CRM.** Out of scope.
- **Production deployment.** Run it locally.

## System design

Read [`docs/architecture/system-diagram.md`](docs/architecture/system-diagram.md) for the diagram.

**Rules the agent follows:**
- It never invents prices, stock, repair slots or warranty terms.
- Structured facts come from validated MySQL tools. No model-written SQL.
- Policy claims come from RAG and must cite a source ID.
- No write happens without an explicit confirmation from the customer.
- Each write carries an idempotency key. The same key twice gives one row.
- Double booking is blocked twice: a row lock and a unique index.

## Demo price rule

**The demo selling price is the retailer source price plus 10%.**

Example: a source price of 1000 ILS gives a demo selling price of 1100 ILS. The values are in `data/demo/approvals.csv`. The chat shows the demo selling price only after a named reviewer approved it.

The retailer source price is a dated observation. It is never shown as a TechCare offer.

## Setup

These steps were written for Windows with PowerShell. Python 3.12 and Docker are needed.

**1. Get the code and install packages.**

```powershell
git clone https://github.com/nadeenJaber509/TechCare-AI.git
cd TechCare-AI
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**2. Start MySQL 8.4.** Pick your own local password. Use the same one in step 3.

```powershell
docker run --name techcare-mysql -e MYSQL_ROOT_PASSWORD=<your-password> -e MYSQL_DATABASE=techcare -p 127.0.0.1:3306:3306 -d mysql:8.4
```

Then create the throwaway test database. Tests need it.

```powershell
docker exec techcare-mysql mysql -uroot -p<your-password> -e "CREATE DATABASE IF NOT EXISTS techcare_test CHARACTER SET utf8mb4"
```

Alternatively, `docker-compose.yml` starts MySQL, loads the fictional demo catalog,
and runs the chat and staff pages. Set `TECHCARE_MYSQL_ROOT_PASSWORD` and
`TECHCARE_STAFF_PASSWORD` in your private `.env` before running:

```powershell
docker compose up -d --build
docker compose ps
docker compose down
```

Open chat at `http://127.0.0.1:8501` and staff at `http://127.0.0.1:8502`.
Compose binds all ports to localhost and keeps MySQL data in a named volume.
`docker compose down` keeps that volume; do not add `-v` when preserving demo records.
Use an alphanumeric MySQL password so it can also appear in the container's
database URL. Do not run database integration tests against this demo database.

**3. Create `.env`.** Copy `.env.example` to `.env`. Fill in the values. `.env` is git-ignored. Never commit it.

| Variable | What it is |
|---|---|
| `TECHCARE_DATABASE_URL` | Demo database. Example: `mysql+pymysql://root:<your-password>@127.0.0.1:3306/techcare` |
| `TECHCARE_TEST_DATABASE_URL` | Throwaway test database. The name must contain `test`. It is dropped and recreated by tests. |
| `GROQ_API_KEY` | Needed for the chat model and for voice. |
| `GEMINI_API_KEY` | Optional. Only for the model testing lab. |
| `TECHCARE_STAFF_PASSWORD` | Staff page password. At least 8 characters. |
| `TECHCARE_MYSQL_ROOT_PASSWORD` | Root password for the Compose MySQL container. |

For Compose, the MySQL root and staff passwords are required. Set `GROQ_API_KEY`
to use chat and voice; without it, those requests cannot reach the models. The
project's Groq **Allowed Models** must include `openai/gpt-oss-120b` for chat and
`whisper-large-v3` for voice (the configured defaults). If voice returns HTTP 403
with `model_permission_blocked_project`, enable `whisper-large-v3` for the Groq
project that owns the key. A valid key alone does not grant model access. Keep
keys and passwords in the private `.env`, and use fictional customer details in demos.

**Warning:** a variable already set in your PowerShell session beats `.env`. If `TECHCARE_DATABASE_URL` is set from an older project, the app talks to that database. Check with `$env:TECHCARE_DATABASE_URL`. Clear it with `Remove-Item Env:TECHCARE_DATABASE_URL`.

**4. Load the demo data if you used the standalone `docker run` command.**
Compose runs this step automatically after MySQL is healthy. The setup script is safe
to run again.

```powershell
python -m scripts.setup_demo
```

This creates the schema, imports the catalog and demo data, adds repair slots, and replays the recorded approvals.

## Run

**Customer chat:**

```powershell
streamlit run chat_app.py
```

Click **Voice input** to use the microphone. Pick the language, record, check the text, then send.

**Staff page** (local only):

```powershell
streamlit run staff_app.py --server.address 127.0.0.1 --server.port 8502
```

## Tests

Run all tests. They need `TECHCARE_TEST_DATABASE_URL` in the PowerShell session. pytest does not read `.env` by itself. Without it, 108 tests are skipped.

Load `.env` into this session, then run the tests:

```powershell
Get-Content .env | ForEach-Object { if ($_ -match '^\s*([^#=\s]+)\s*=\s*(.*)\s*$') { [Environment]::SetEnvironmentVariable($matches[1], $matches[2].Trim('"').Trim("'"), 'Process') } }
python -m pytest -q
```

Last full run on a clean clone on Windows: **395 passed**, 0 failed, 0 skipped. It takes about 3 minutes.

Latest delivery-branch verification on macOS, Python 3.12 and MySQL 8.4:
**415 passed**, 0 failed, 0 skipped, 2 subtests passed in 46.34 seconds.
64 dependency deprecation warnings were reported.


## Evaluation

Full results are in [`docs/evaluation-report.md`](docs/evaluation-report.md). Raw outputs are in `data/evaluation/`.

| Check | Command | Result |
|---|---|---|
| RAG, dev set (30 questions) | `python -m scripts.eval_rag` | Recall@3: 20 of 22 answerable |
| RAG, hold-out (20 questions) | `python -m scripts.eval_rag_holdout` | Recall@3 71%, Recall@5 86% |
| Booking (9 checks) | `python -m scripts.eval_booking` | 9 of 9 |
| Price and stock (20 questions) | `python -m scripts.eval_price_stock` | 0 wrong |
| Speech to text | `python -m scripts.eval_stt` | WER 16.1%, CER 2.3% (5 sentences) |
| Negative cases | `tests/test_negative_cases.py` | 15 of 15 |

`eval_booking` resets the test database. It refuses to run if the name has no `test`.
`eval_price_stock` and the voice check call Groq. The free tier allows about 10 requests per minute.

## Known limitations

**Voice sample size.** The speech result comes from 5 sentences, not 30. Treat it as a first signal.

**Arabic dialect.** Errors seen: "وبدي" heard as "وبدأ", "شيكل" heard as "شكل". The second one changes the meaning. Always check the transcript before sending.

**RAG on warranty questions.** The hold-out set missed some warranty questions at k=3 (for example Samsung warranty). The chat uses k=5 and a similarity threshold of 0.80. The ranges of answerable and unanswerable questions overlap, so a threshold cannot separate them fully.

**Out-of-stock answers.** If a product has stock 0, the answer can list other products and not say the asked product is out of stock.

**Rate limit.** The free Groq tier answers 429 when requests are too fast. The agent shows a safe message.

**Staff page.** One shared password. Changes are not tied to a person.

**Conversation ownership.** Demo mode keeps a random owner token in the browser session. After a refresh, old chats can be unreachable. See the OIDC section below.

For a fake-data, end-to-end demo and a second-machine checklist, see
[`docs/delivery-validation.md`](docs/delivery-validation.md). Spoken replies remain out of scope.

## Conversation memory and OIDC

Each text exchange is stored in the `sessions` and `messages` tables. Every read and write checks the owner hash.

For an existing database, review and apply `backend/db/migrations/003_conversation_memory.sql` yourself. Do not apply it to the demo database automatically. New databases get the columns from `backend/db/schema.sql`.

For durable ownership, set `TECHCARE_AUTH_MODE=oidc`, configure an OIDC provider in Streamlit secrets, and set `TECHCARE_OWNER_SECRET` to at least 32 bytes. Keep `.streamlit/secrets.toml` out of version control. OIDC credentials are not in this repository.

## Repository structure

```text
TechCare-AI/
├── chat_app.py              customer chat
├── voice_panel.py           voice input panel
├── staff_app.py             staff page
├── backend/
│   ├── agent/               LangGraph agent, booking and support flows
│   ├── db/                  schema, migrations, connection
│   ├── models/              Pydantic models
│   ├── rag/                 chunks and retriever
│   ├── tools/               products, booking, tickets, staff
│   └── voice/               speech to text
├── data/
│   ├── catalog/             product records
│   ├── demo/                demo stock, repair slots, approvals
│   ├── knowledge_base/      fictional store policies
│   └── evaluation/          questions, transcripts, results
├── scripts/                 setup, seeding, evaluation
├── evaluation/              offline and live agent evaluation
├── tests/
└── docs/
```

## Privacy and licensing

- The assistant says it is an AI.
- Keep secrets in `.env`. Commit `.env.example` without values.
- Use fake phone numbers in demos, for example `0590000000`.
- Do not commit private recordings or personal data.
- Retailer pages are price evidence. They are not permission to copy text or images.

## More documents

- [`docs/evaluation-report.md`](docs/evaluation-report.md): measured results and limits.
- [`docs/architecture/system-diagram.md`](docs/architecture/system-diagram.md): system diagram.
- [`docs/architecture/database-design.md`](docs/architecture/database-design.md): database design.
- [`docs/data-sources.md`](docs/data-sources.md): where the catalog data came from.
- [`docs/TechCare_AI_Project_Proposal_Final.pdf`](docs/TechCare_AI_Project_Proposal_Final.pdf): original proposal.

---

*TechCare AI is an educational training prototype. It does not represent a real store, real inventory, guaranteed prices or a live phone service.*
