# Support tickets

The chat agent offers a human support ticket for unresolved problems. Explicit requests open the form immediately. Opening or reviewing the form does not write to MySQL. A ticket is saved only after the customer presses **Confirm submission**. The success response uses `staff_tickets.ticket_id` to form `TC-T-00000001` style references.

The form requires a name, phone or email, and issue description. A device or order reference is optional. These details are stored in `staff_tickets.summary`; no email or external notification is sent. The ticket status uses the existing `open` default. A stable idempotency key for each reviewed form prevents duplicate submissions, including concurrent clicks.

## Existing databases

The new `idempotency_key` column and unique index require [migration 002](../backend/db/migrations/002_staff_ticket_idempotency.sql) on any database created before this feature. Review the migration and apply it once with a MySQL account authorized for schema changes. The application does not apply it automatically. Existing tickets keep `NULL` keys and remain readable.

```bash
mysql --database=techcare_demo < backend/db/migrations/002_staff_ticket_idempotency.sql
```

Use the database name actually configured for `TECHCARE_DATABASE_URL`. The command uses your local MySQL authentication configuration; do not put passwords in the command. Fresh databases created from `backend/db/schema.sql` already include the column and index.

## Run and test

Set `TECHCARE_DATABASE_URL` and `GROQ_API_KEY` in the environment or the existing root `.env`, then run:

```bash
.venv/bin/python -m streamlit run chat_app.py
```

For automated tests, use a dedicated disposable `techcare_test` database and set `TECHCARE_TEST_DATABASE_URL` to its SQLAlchemy URL. The shared DB fixture resets that database between integration tests. Never point it at `techcare_demo`.

```bash
.venv/bin/python -m pytest -q
```

Manual scenario: ask `My HP laptop still won't turn on. I need someone to help me.` Accept the support offer, fill in the form, select **Review ticket**, verify the details, then select **Confirm submission**. The chat shows the reference returned after MySQL saves the row. Refreshing the page does not submit another ticket.
