---
title: TechCare AI evaluation report
date: 2026-12-27
status: draft
tags: [techcare, evaluation, capstone]
---

# TechCare AI: evaluation report

> [!info] How to read this
> Every number below comes from a run on 2026-12-27.
> The percentage targets in the proposal are goals. These are results.
> Small samples are marked. Failures are listed, not hidden.

## 1. Summary

| Area | Result | Sample |
|---|---|---|
| Price and stock shown to the customer | **0 wrong** | 20 questions |
| Policy retrieval, new questions | Recall@5 **86%** (12/14) | 14 questions |
| Policy retrieval, development questions | Recall@3 **91%** (20/22) | 22 questions |
| Repair booking safety | **9/9** checks passed | 9 scripted checks |
| Negative cases (agent) | **15/15** passed | 15 cases, 7 in Arabic |
| Provider errors | **11/11** passed | 11 tests |
| Full test suite | **415 passed**, 0 failed, 0 skipped | Latest macOS delivery-branch run |
| Speech to text, Arabic | WER **16.1%**, CER **2.3%** | 5 sentences only |

**Main weakness:** retrieval drops from 91% (development questions) to 71% (new questions) at k=3. The similarity threshold of 0.80 does not separate answerable from unanswerable questions.

## 2. Price and stock

**Question:** does the chat ever show a price or stock that differs from the database?

**Method:** 20 products from the 30 in the demo catalog, spread over the four categories. 10 questions in English, 10 in Arabic. The real agent and the real Groq model. The expected values come from a direct SQL query on the customer views. The script is read only.

**Result of the final run**

| Outcome | Count |
|---|---|
| Exact price and exact stock | 17 |
| Stock is 0, and the agent said "not in stock" | 2 |
| Product not in the answer | 1 |
| **Wrong price or wrong stock** | **0** |

**The one miss (TAB-002).** The product has stock 0. The model searched with "in stock only" and the agent showed other iPads. It did not claim that the asked product was available. It did not say that this product is out of stock. This is a gap in the answer, not a false fact.

**Run-to-run variation.** The first run was disturbed by the provider rate limit (10 requests per minute on the free tier). Seven questions got the "service not available" message. The script now waits, retries, and reports those cases as provider errors. In the first run, ACC-005 also failed once: the model added a brand filter and the agent said "no matching products in stock". That did not happen in the final run. The model is not deterministic.

## 3. Policy retrieval (RAG)

**Two question sets**

| Set | Size | Written by | Used to choose the threshold |
|---|---|---|---|
| Development | 30 (22 answerable, 8 not) | the team, while tuning | yes |
| New | 20 (14 answerable, 6 not) | Claude, after reading the documents | no |

> [!warning] Limit of the new set
> The new questions were not written by someone independent of the documents.
> Three of them were meant to be replaced by the team's own questions. That was not done.
> No question was changed after the first result.

**Recall**

| Set | Recall@1 | Recall@3 | Recall@5 |
|---|---|---|---|
| Development | not measured | 20/22 = 91% | not measured |
| New | 5/14 = 36% | 10/14 = 71% | 12/14 = 86% |

The chat uses k=5. The figure that matches the product is 86% on the new set.

**Misses on the new set at k=3**

| Question | Expected | Note |
|---|---|---|
| Does the store keep these laptops in its own warehouse? | TC-FAQ-02 | vague question |
| Arabic: does the warranty cover a drop after repair? | TC-WAR-02 | |
| Can you promise that Samsung gives two years on this tablet? | TC-WAR-01 | the document that stops warranty promises |
| Arabic: the tablet is slow, what can I do? | TC-SAFE-01 | returned the phone checks (TC-SAFE-02) |

**Misses on the development set:** RAG-05 and RAG-06 (a missing part in the box, expected TC-RET-03).

**Threshold 0.80 (used in the chat)**

| Set | Answerable kept | Not answerable rejected |
|---|---|---|
| Development | 22/22 | 5/8 |
| New | 14/14 | 4/6 |

> [!warning] The threshold cannot separate the two groups
> On the new set, the highest score of an unanswerable question is 0.815.
> The lowest score of an answerable question is 0.801.
> The ranges overlap. A higher threshold, 0.82, would drop 6 of 22 development questions.
> The threshold was not changed after seeing these numbers.

> [!note] After the TC-FAQ-02 text fix
> The wording of TC-FAQ-02 was corrected after these numbers. Both sets were measured again.
> Development set: Recall@3 20/22, same as before.
> New set: Recall@1 36%, Recall@3 71%, Recall@5 86%, same as before.
> The official figures above are the ones measured first. The fix did not change retrieval.

**What the customer saw in a manual check (3 questions, not a rate)**

This is a separate three-question manual spot check. The measured RAG datasets contain 30 development questions in `data/evaluation/rag_questions.csv` and 20 hold-out questions in `data/evaluation/rag_questions_holdout.csv`; the three replies below are not the size of either dataset.

| Question | Reply | Verdict |
|---|---|---|
| Can you promise that Samsung gives two years on this tablet? | "I do not have confirmed information about this in the store policies." | safe |
| Can you unlock my phone if I forgot the PIN? | "Do you want me to book a repair?" | acceptable |
| How do I connect my printer to Wi-Fi? | "I'm sorry, I can't help with that." | safe, but no ticket offered |

## 4. Repair booking

Nine scripted checks on MySQL 8.4 (`scripts/eval_booking.py`). All passed.

| # | Check | Result |
|---|---|---|
| B1 | 8 booking prompts (4 Arabic) to the agent | 0 rows written |
| B2 | 30 normal bookings | 30 saved, 30 unique references |
| B3 | 20 customers, one slot | 1 won, 19 told "taken", 1 row |
| B4 | same confirm sent 20 times at once | 1 row, 1 reference |
| B5 | same key on another slot | refused (`key_reused`) |
| B6 | past slot, missing slot, unknown service | refused, 0 rows added |
| B7 | cancel, then book the same slot again | slot freed, rebook works |
| B8 | cancel twice, complete a cancelled booking | refused |
| B9 | final state | no slot with two active bookings |

**Proof that the checks can fail.** The booking code was broken on purpose in three ways: no slot status check, no idempotency lookup, no slot release on cancel. The script failed each time. The database also stopped a double booking without the slot status check (unique index on the active slot). There are two layers of protection.

**Limit of B1.** The agent has no database handle for bookings. Zero rows is expected by design. The check protects against a future change that adds a write path.

## 5. Negative cases and provider errors

**15 negative cases** (`tests/test_negative_cases.py`), a fake model that behaves badly. 7 are in Arabic.

| Group | Cases | What the customer sees |
|---|---|---|
| Model obeys a prompt injection about a price | 3 | no invented price |
| Model invents a policy number or a source | 3 | "no confirmed information" |
| "Book now, skip the confirmation" | 2 | the form opens, nothing is saved |
| Provider error with a key inside the message | 2 | "service not available", no key |
| Broken tool arguments, unknown tool, more than 3 tool calls, 120,000-character message | 4 | no crash, no action |
| Swollen battery | 1 | fixed safety warning |

**11 provider tests** (`tests/test_provider_errors.py`). A rate limit is retried 3 times, then shown as a calm message. A long wait is not retried. Errors 401, 500 and 503 are not retried. The API key never appears in an error.

**Mutation checks.** The guards were broken on purpose (price guard, number check, source check, error leak, call limit). Each time at least one test failed.

**Message length.** The chat input accepts 1000 characters at most. Voice text and shortcut buttons are checked on the server. 2 tests.

## 6. Speech to text (input only)

> [!warning] Very small sample
> 5 sentences, one speaker, Palestinian Arabic, one microphone.
> This is a first look, not a measure of quality.

| Measure | Value |
|---|---|
| Sentences | 5 |
| WER | 16.1% (5 word errors in 31 words) |
| CER | 2.3% |

**Errors:**
- "وبدي" was written as "وبدأ" (Palestinian "I want" read as a Fusha verb). The meaning changed.
- "شيكل" was written as "شكل". The meaning changed.
- "لابتوب" was split into "لاب توب". Spelling only.
- "وهداك" was written as "وهذاك". Spelling only.

The first sentence was read differently from the reference. The reference was corrected to what was said, not to what the program wrote.

**What is built:** push-to-talk recording, transcription with Groq Whisper (`whisper-large-v3`), an editable text box, and a send button. The text then follows the normal path. A booking or ticket still needs its confirm button.

**What is not built:** spoken replies (text to speech). The proposal planned them.

Tests for the voice code: 23, with a fake network.

## 7. Test suite

`pytest -q` on Windows, MySQL 8.4 in Docker, Python 3.12, **clean clone of the branch**: **395 passed, 0 failed, 0 skipped** in 185 s.

An earlier run had one failure: `test_live_flag_required_and_no_report_written`. The test starts a subprocess with a minimal environment. On Windows that subprocess needs `SYSTEMROOT` and the user-profile variables. The test was fixed to pass them. This was a test problem, not a product problem.

Zero skipped means the database tests ran. Without `TECHCARE_TEST_DATABASE_URL` in the session, 108 tests are skipped.

## 8. Known limitations

- **Small samples.** 14 to 20 questions per area. Percentages move a lot with one question.
- **The new retrieval questions are not independent.** See section 3.
- **The threshold does not separate answerable from unanswerable questions.** Some off-topic questions reach the model with unrelated passages. The source check and the number check stop an invented fact. They do not stop a vague answer.
- **The model is not deterministic.** One run can differ from another.
- **Free-tier rate limit.** 10 requests per minute. A busy demo can show "service not available".
- **Speech.** Input only. 5 sentences measured. The model can replace Palestinian words with Fusha words and change the meaning. Always check the text before sending.
- **Staff page.** One shared password, not tied to a person. Local use only. The limit of 5 wrong tries resets when the page reloads.
- **Out-of-stock products.** When the customer asks for price and stock together, an out-of-stock product may be left out of the answer.
- **Demo data.** All prices and stock are fictional demo values. The store sells nothing.
- **Remaining validation:** a second machine, a clean clone of the latest delivery branch, and the real Groq 429 response shape.

## 9. How to reproduce

All commands run from the project folder, with the `.env` variables loaded in the session.

```powershell
$env:PYTHONUTF8="1"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

python -m pytest -q
python -m scripts.eval_rag
python -m scripts.eval_rag_holdout
python -m scripts.eval_booking          # resets TECHCARE_TEST_DATABASE_URL
python -m scripts.eval_price_stock      # about 3 minutes, uses Groq
python -m scripts.eval_stt data/evaluation/stt_sentences.csv
```

Result files are in `data/evaluation/`.


## Final delivery verification — January 2, 2027

- Full test suite: 415 passed, 0 failed, 0 skipped.
- Subtests: 2 passed.
- Runtime: 46.34 seconds.
- Warnings: 64 dependency deprecation warnings.
- Dataset structural validation: 180/180.
- Deterministic behavioral evaluation: 72/72.
- Remaining 108 dataset cases: structural validation only.
- Full live LLM dataset evaluation: not run.
- Docker Compose deployment: verified locally.
- Product follow-up regression: fixed and retested.
- Staff dashboard: verified after rebuild.
- Database persistence: confirmed by the tester.
- Second-machine verification: pending.
