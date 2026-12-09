# Pocket · Trusted Ledger

**Reliable data → trustworthy AI → retention.** A Pocket personal-finance backend that deduplicates bank webhooks, reconciles with the bank every minute, learns category corrections, and lets AI (Gemini) speak *only* over verified aggregates, with a jev guard in front and a fact-checker behind it. Built for the Genesis IT School case.

▶ **Demo video:** https://www.youtube.com/watch?v=VAmr3-OzGyw

![Dashboard](docs/screenshots/11-dashboard-data-trust.png)

## The problem, in numbers

The case data says the retention problem is **data trust**, not AI quality:

| Signal in the case data | What it means |
|---|---|
| **27%** amount errors in AI insights on **incomplete** data vs **4%** on complete data (Lite model) | The model is fine. The inputs are not. |
| `duplicate_transaction` events | The same bank operation imported twice, so spending is overstated (e.g. U0037: insight said Shopping **$319.96**, truth **$159.98**). |
| `sync_failed`, `imported_date` days after `event_date` | Sync gaps, so spending is understated (e.g. U0006: insight said **$46.07**, truth **$83.26**). |
| `category_corrected` events | Wrong categories that users fix by hand, again and again. |
| Cancellation reason `missing_transactions` | Users leave when the numbers look wrong. |

An AI coach on top of an unreliable ledger just says wrong things more fluently.

## What the feature does

**Trusted Ledger** (always on)
- **Ingest**: HMAC-signed webhooks with a replay window; idempotent on `bank_txn_id`. An exact duplicate is blocked, a fuzzy duplicate (same user, merchant, amount within 48 h) is quarantined for the user to confirm or reject and is excluded from every total.
- **Reconcile** every 60 s (and on demand): diff with the bank, recover missing transactions, log the gap length.
- **Categorize**: learned user rule > static rule > bank hint > Gemini > Other. One correction creates a rule and fixes the merchant's past transactions.
- **Data Trust meter**: `complete | partial | stale` with reasons, always visible in the UI.

**AI on top** (enabled only when keys are set)
- **AI Insights** (push): verified aggregates → Gemini → fact-check of every `$` and `%`, one regeneration, then a deterministic template. Shows the original Pocket number next to the verified one.
- **AI Finance Chat** (pull, our headline feature): the *most-asked questions* grid first, free text second. Pipeline per message: **jev guard → verified aggregates → data-trust check → Gemini → fact-check**. Spam is blocked with **0 Gemini tokens**; partial data is stated *before* the answer; each answer carries a Verified / Partial badge, tokens and $ at Lite prices.

Both AI features share one ledger, one aggregates layer and one fact-checker.

<!-- screenshot: docs/screenshots/chat.png -->
![AI Chat](docs/screenshots/chat.png)

## Architecture

```mermaid
flowchart LR
  UI[React UI] -->|REST + SSE| NG[nginx :3000]
  NG --> API
  BANK[Mock bank :8081<br/>chaos panel] -->|HMAC-signed webhook| ING
  subgraph API[api :8000 - FastAPI]
    ING[Ingest + dedup] --> CAT[Categorize] --> DB[(Postgres)]
    REC[Reconcile every 60s] -->|GET transactions since| BANK
    REC --> ING
    CMP[Data completeness]
    AGG[Verified aggregates]
    INS[AI Insights]
    CHAT[AI Chat]
    FCK[Fact-check]
    EVT[Events: DB + SSE + emoji logs]
  end
  DB --> AGG
  INS --> CMP & AGG
  INS --> GEM[[Gemini]]
  INS --> FCK
  CHAT --> JEV[[jev guard]]
  CHAT --> CMP & AGG
  CHAT --> GEM
  CHAT --> FCK
```

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · API contract: [docs/API.md](docs/API.md).

## Quickstart

Requires Docker Desktop (or Docker Engine + the compose plugin).

```bash
cp .env.tmpl .env          # Windows: copy .env.tmpl .env
# edit .env:
#   GEMINI_API_KEY=...     free key from https://aistudio.google.com/apikey
#   optional: JEV_BASE_URL / JEV_API_KEY / JEV_MODEL (any OpenAI-compatible endpoint, e.g. OpenRouter); without them the guard is a Gemini classifier call
docker compose up --build
```

Open **http://localhost:3000**. API docs: http://localhost:8000/docs, mock bank: http://localhost:8081/docs.

Without `GEMINI_API_KEY` the AI Insights and AI Chat nav items are hidden and everything else (ledger, dedup, reconciliation, categories, Live Pipeline) keeps working. AI Chat additionally needs all three `JEV_*` values: we never ship an unguarded chat.

Handy: `make up|down|logs|unit|test|reset|smoke-real`, or `.\scripts\run.ps1 <command>` on Windows. `make logs` shows the readable emoji pipeline log (`📥 WEBHOOK_RECEIVED`, `🛡️ DUPLICATE_BLOCKED`, `🔁 RECONCILED` ...).

Demo reset between takes: `curl -X POST http://localhost:8000/api/demo/reset`.

## Tests

```bash
make unit      # api unit tests (dedup, fact-checker, guard parsing, completeness, signatures, pricing)
make test      # e2e suite on an isolated stack: db-test, bank-test, api-test and an ai-stub (no AI quota used)
# or, without make:
docker compose run --rm --no-deps api pytest -v
docker compose --profile test run --rm e2e
make smoke-real   # one real call to jev + Gemini using the keys in .env
```

The e2e stack runs with a 5 s reconcile interval and stub jev/Gemini HTTP servers, so results are deterministic. CI (`.github/workflows/ci.yml`) runs the same commands.

## Test cases on real Pocket data

Every case is **input → processing → output**; run them from the **Test Cases** page or via `POST /api/testcases/{id}/run`. Full numbers: [docs/TEST_CASES.md](docs/TEST_CASES.md).

| Case | User | Broken data | What the Trusted Ledger does | Result |
|---|---|---|---|---|
| TC1 Clean data | U0002 | none | webhook → stored → trust complete → insight fact-checked | Pocket $71.55 = verified $71.55 |
| TC2 Duplicate charge | U0037 | Mall Shop $159.98 imported twice | exact resend blocked, fuzzy copy quarantined | Pocket said $319.96, verified $159.98 |
| TC3 Sync gap | U0001 | `sync_failed`, dropped webhooks | gap detected, trust = partial, reconcile recovers | $150.04 (flagged partial) → $233.29 after +$83.25 recovered |
| TC4 Wrong category | U0117 | bank labels Allegro as Groceries | correction learned as a rule, past txns re-categorized | Groceries $265.18 → $192.78 |
| TC5 Chat, clean | U0002 | none | jev allowed → SQL aggregates → Gemini → fact-check | badge Verified |
| TC6 Chat, spam | U0002 | spam message | the guard blocks it | answer call skipped (0 Gemini tokens with jev) |
| TC7 Chat, sync gap | U0006 | dropped webhook | answer starts with the partial-data caveat | Partial → Verified after reconcile |

## Security

- Secrets live in `.env` (git-ignored); only `.env.tmpl` is committed. The Gemini and jev keys exist **only in the api container**, never in the browser.
- Bank webhooks: HMAC-SHA256 over `timestamp.body`, 5-minute replay window, idempotency on `bank_txn_id`; forged signatures get `401` and nothing is stored.
- Every chat question passes a guard before the answer call: jev when `JEV_*` is set (e.g. OpenRouter), otherwise a Gemini classifier call. Fail closed when the guard is unreachable; per-user rate limit; pydantic validation on every input.
- CORS restricted to the web origin; nginx sets `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, CSP.
- Non-root containers, pinned base images, healthchecks with `depends_on: condition: service_healthy`; no secrets in logs.

## Project structure

```
.
├── docker-compose.yml        dev stack (db, bank, api, web) + test profile (db-test, bank-test, api-test, ai-stub, e2e)
├── .env.tmpl                 copy to .env
├── Makefile, scripts/        make targets, Windows run.ps1, smoke_real.py
├── data/                     Pocket CSV subset + showcase.json
├── services/
│   ├── api/                  FastAPI: ingest, dedup, reconcile, categorize, analytics, insights, chat, guard, factcheck, events
│   ├── bank/                 mock bank + chaos panel
│   ├── ai-stub/              stub jev + Gemini for tests
│   └── web/                  React + Vite + Tailwind + Recharts, nginx
├── e2e/                      pytest + httpx suite
└── docs/                     API.md, ARCHITECTURE.md, TEST_CASES.md, PITCH.md, DEMO_PLAN.md, screenshots/
```

## Screenshots

| | |
|---|---|
| ![How it works](docs/screenshots/01-how-it-works.png) How it works | ![Live Pipeline](docs/screenshots/02-live-pipeline.png) Live Pipeline and bank chaos panel |
| ![Duplicate review](docs/screenshots/03-transactions-duplicate-review.png) Suspected duplicate, user decides | ![Sync gap](docs/screenshots/04-gap-detected-data-partial.png) Duplicate blocked, webhook dropped, data partial |
| ![Category rule](docs/screenshots/05-category-rule-learned.png) Category correction | ![Insight fact-check](docs/screenshots/06-ai-insight-fact-check.png) AI Insight with fact-check details |
| ![Most asked questions](docs/screenshots/07-chat-most-asked-questions.png) AI Chat: most asked questions | ![Verified answer](docs/screenshots/08-chat-verified-answer.png) Verified chat answer |
| ![Pipeline timeline](docs/screenshots/09-chat-pipeline-timeline.png) Guard, data, trust, Gemini, fact-check | ![Test case](docs/screenshots/10-test-case-sync-gap.png) Test case: sync gap |

## License

MIT, see [LICENSE](LICENSE).
