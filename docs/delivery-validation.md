# Delivery validation and demo script

Use fictional details only. The Docker Compose stack binds MySQL, chat, and staff to `127.0.0.1`. It creates its own named MySQL volume and runs `scripts.setup_demo` after MySQL is healthy. Do not point `TECHCARE_TEST_DATABASE_URL` at `techcare` or `techcare_demo`; the test suite drops and recreates its target.

## Final verification commands

From the feature branch, with a private `.env` containing `TECHCARE_MYSQL_ROOT_PASSWORD` and `TECHCARE_STAFF_PASSWORD` (at least eight characters), plus `GROQ_API_KEY` for chat and voice:

```sh
docker compose config -q
docker compose up -d --build
docker compose ps
curl -fsS http://127.0.0.1:8501/_stcore/health
curl -fsS http://127.0.0.1:8502/_stcore/health
```

With a separately created **techcare_test** database and `TECHCARE_TEST_DATABASE_URL` set to its URL:

```sh
.venv/bin/python -m pytest -q
PYTHONPATH=. .venv/bin/python evaluation/run_offline.py
git diff --check
```

The test database is destroyed and rebuilt by pytest fixtures. Keep the demo URL in `TECHCARE_DATABASE_URL` and the test URL in `TECHCARE_TEST_DATABASE_URL`; verify their database names before running tests.

## Manual demo, in order

Every live text-chat prompt below calls Groq; the voice step also calls Groq Whisper.
Run these steps only after approving the corresponding quota use. The automated
tests use fake providers and do not incur those calls.

1. Open chat at `http://127.0.0.1:8501`. Confirm the page loads, the Navy and Teal layout is intact, and the header says voice input with text replies. In demo mode, use a fresh browser session; no real customer identity is needed.
2. Ask **“Show available HP laptops under 4000 ILS.”** Check product cards against the approved demo price and fictional stock in the customer views. An out-of-stock or unapproved record must not appear as available.
3. Ask **“Which one is better for programming?”** Check that the answer compares refreshed product facts, gives a recommendation, and does not invent battery life or benchmark scores.
4. Ask **“What is the return policy?”** Check for a retrieved TechCare source ID and that actual refunds are not promised.
5. Ask **“My laptop screen is broken. Can I book a repair?”** The form may open; no row should be written until pressing its confirm button. For a safe demo confirmation only, enter **Demo Customer**, **0590000000**, **Demo Laptop**, and **Screen issue for training**, choose an available slot, review, then confirm once. Repeating the confirmation must not create a duplicate booking.
6. Ask **“Open a support ticket so staff can follow up.”** Use **Demo Customer**, **0590000000**, and **Training-only support request**. Review before confirmation. Confirm once, then verify no duplicate ticket on repeat.
7. Open a second chat, switch back to the first, and verify its messages and product context persist. In another owner/browser session, verify the first session is not listed. Demo-mode browser refresh can lose the random owner token; durable cross-device ownership needs configured OIDC.
8. Open staff at `http://127.0.0.1:8502`. Verify that no booking or ticket details appear before password entry and that a wrong password is rejected. Sign in with the local test password, verify the two fake records and masked contacts, and exercise status controls only on fake records.
9. Open **Voice input**. Record a harmless fake query, review or edit the transcript, then send it. A recording must not be saved as a booking or ticket without the corresponding confirmation. Replies remain text only.

The automated tests cover mocked chat/tool routing, RAG source guards, booking and ticket confirmation, owner isolation, staff authentication, and the voice panel. The browser steps above are not claimed as passed until someone executes them and records results.

## Persistence and second-machine check

On a disposable Compose project, record the number of approved products and fake demo bookings, run `docker compose restart mysql chat staff`, wait for healthy status, and query the same counts again. Do not use `docker compose down -v`; that deletes the named volume.

For a second machine, keep ports bound to localhost and use an SSH tunnel from that machine, for example `ssh -L 18501:127.0.0.1:8501 -L 18502:127.0.0.1:8502 user@host`. Open `http://127.0.0.1:18501` and `http://127.0.0.1:18502` on the second machine. Verify page load and staff access restrictions with fake data. Do not expose the staff port directly to a LAN. The current environment has not performed this second-machine check.
