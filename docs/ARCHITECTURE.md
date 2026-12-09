# Architecture

```mermaid
flowchart LR
  subgraph Browser
    UI[React web UI]
  end
  subgraph web[web container :3000 - nginx]
    NG[static files + proxy /api, /webhooks<br/>SSE: proxy_buffering off]
  end
  subgraph api[api container :8000 - FastAPI]
    ING[ingest<br/>HMAC + replay window<br/>idempotency]
    DED[dedup<br/>exact = blocked<br/>fuzzy = quarantined]
    CAT[categorize<br/>rules > static > bank hint > Gemini > Other]
    REC[reconcile<br/>APScheduler every N s]
    CMP[completeness<br/>complete / partial / stale]
    ANA[analytics<br/>verified aggregates]
    INS[insights]
    CHT[chat]
    GRD[guard.py<br/>jev adapter]
    LLM[llm.py<br/>Gemini adapter]
    FCK[factcheck<br/>every $ and %]
    EVT[events<br/>DB + SSE + emoji logs]
  end
  DB[(Postgres 16)]
  BANK[bank :8081<br/>mock bank + chaos panel]
  JEV[[jev<br/>OpenAI-compatible /chat/completions]]
  GEM[[Gemini<br/>google-genai]]

  UI -->|REST + SSE| NG --> api
  BANK -->|signed webhook<br/>X-Bank-Signature| ING
  ING --> DED --> CAT --> DB
  REC -->|GET /accounts/id/transactions| BANK
  REC --> ING
  CMP -->|GET /accounts/id/head| BANK
  ANA --> DB
  INS --> CMP
  INS --> ANA
  INS --> LLM --> GEM
  INS --> FCK
  CHT --> GRD --> JEV
  CHT --> CMP
  CHT --> ANA
  CHT --> LLM
  CHT --> FCK
  UI -. chaos buttons via /api/chaos/* .-> BANK
  ING & REC & INS & CHT --> EVT --> DB
```

## Services

| Service | Port | Role |
|---|---|---|
| `bank` | 8081 | In-memory "truth" ledger seeded from the CSV for the 8 showcase users. Signs webhooks (HMAC-SHA256 over `timestamp.body`), serves `/accounts/{user}/transactions?since=` and `/accounts/{user}/head`, and the chaos endpoints (`/chaos/send-normal`, `send-duplicate` exact/fuzzy, `drop-webhook`, `wrong-category`, `burst`, `bad-signature`, `reset`). |
| `api` | 8000 | FastAPI + SQLAlchemy 2 + Postgres. Trusted Ledger, reconciliation, categorization, analytics, AI insights, AI chat, SSE event stream, test-case runner. |
| `db` | - | postgres:16-alpine with a healthcheck. |
| `web` | 3000 | React + nginx (built by the web agent). |
| `ai-stub` | 9000 | Test profile only. Imitates jev (`/v1/chat/completions`) and Gemini (`/v1beta/models/{m}:generateContent`) over real HTTP; `GET /stats` counts calls. |
| `e2e` | - | Test profile only. pytest + httpx against `api-test` / `bank-test` / `ai-stub`. |

## The pipeline

1. **Ingest**: `POST /webhooks/bank` verifies `X-Bank-Signature` (HMAC over `X-Bank-Timestamp + "." + raw body`) and a 5 minute replay window. `bank_txn_id` is UNIQUE, so a resend is an **exact duplicate**: nothing stored, `DUPLICATE_BLOCKED`. A different id with the same user, merchant, amount and a date within 48 h is a **fuzzy duplicate**: stored as `suspected_duplicate`, excluded from every total until the user confirms or rejects it.
2. **Reconcile**: every `RECONCILE_INTERVAL_SECONDS` (and on demand) the api pulls the bank's list per user and diffs it with the ledger: missing rows are inserted (`recovered = true`), ledger ids unknown to the bank are reported. Each run is stored in `reconciliation_runs`; the UI shows a countdown from `/api/reconcile/status`.
3. **Categorize**: learned user rule > static merchant map > bank hint > Gemini batch (JSON) > `Other`. Correcting a transaction stores the rule and re-categorizes that user's past transactions of the merchant.
4. **Completeness**: a cheap `head` probe of the bank (transaction count) vs ledger rows with a bank id, plus unreviewed suspected duplicates and the age of the last successful reconciliation: `complete | partial | stale` with reasons.
5. **Insights / Chat** (only when configured, see below): verified SQL aggregates -> Gemini (JSON output) -> **fact-checker** (every `$` amount within 1 cent and every `%` within 0.05 must exist in the aggregates) -> one regeneration -> deterministic template. Cost and tokens are logged per call at the case prices (Lite $0.35/$1.50, Pro $3/$15 per 1M tokens).
6. **Chat** adds the **jev guard** in front (real HTTP call, fail closed) and the trust caveat (partial data is stated before the answer). A blocked question never reaches Gemini.
7. **Events**: every step is written to the `events` table, pushed to `GET /api/events/stream` (SSE) and printed to stdout as emoji lines (`docker compose logs -f api`).

## Feature flags

| Feature | Enabled when |
|---|---|
| AI Insights | `GEMINI_API_KEY` set |
| AI Chat | `GEMINI_API_KEY` **and** `JEV_BASE_URL` + `JEV_API_KEY` + `JEV_MODEL` set |

When disabled the endpoints return `404 {"detail":"feature_disabled"}`, `GET /api/features` says why, and the startup log prints the reason. There is deliberately no keyless "template mode"; the template is only the last resort after two failed fact-checks.

## Contracts we assumed

* **jev**: OpenAI-compatible `POST {JEV_BASE_URL}/chat/completions`, `Authorization: Bearer`, assistant message is JSON `{"verdict": allowed|spam|inappropriate|off_topic|prompt_injection, "reason": "..."}` (tolerant parser: code fences, `label` key, bare words). One file to change: `services/api/app/guard.py`.
* **Gemini**: `google-genai` SDK (`GEMINI_TRANSPORT=sdk`, default) with `response_mime_type=application/json`. For tests `GEMINI_TRANSPORT=rest` makes the same adapter POST `{GEMINI_BASE_URL}/v1beta/models/{model}:generateContent` directly, which the ai-stub serves. One file: `services/api/app/llm.py`.

## Security / practice notes

`.env` is git-ignored (`.env.tmpl` committed); the Gemini and jev keys exist only in the api container; HMAC + replay window on the webhook; pydantic validation everywhere; CORS restricted to `WEB_ORIGIN`; per-user chat rate limit; non-root containers with healthchecks and `depends_on: service_healthy`; no secrets in logs (the webhook secret and API keys are never printed).
