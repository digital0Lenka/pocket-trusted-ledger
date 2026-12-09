# API contract (HTTP + SSE)

This is the contract the web app builds against. The api is FastAPI (`/docs` serves the live OpenAPI, but this file is the
source of truth for behaviour and event semantics).

* Base URL in the browser: **same origin** (`/api/...`), nginx proxies to `http://api:8000`. Direct (dev) URL: `http://localhost:8000`.
* All routes are under `/api` except the bank webhook (`POST /webhooks/bank`, called by the bank, never by the browser) and `GET /health`.
* JSON everywhere. Money = USD as JSON numbers with 2 decimals (`12.4` means $12.40: always format with `toFixed(2)`). Dates = `YYYY-MM-DD`, timestamps = ISO 8601 UTC.
* There is no login. Every user-scoped endpoint takes `user_id` (query for GET/DELETE, body for POST). The showcase users are listed by `GET /api/users`.
* Errors: HTTP status + `{"detail": "<code>"}`. Codes: `unknown_user` (404), `feature_disabled` (404), `transaction_not_found` (404), `invalid_category` (422), `not_a_suspected_duplicate` (409), `reconcile_busy` (409), `rate_limited` (429, body also has `retry_after_s`), `unknown_testcase` (404), `bank_error: ...` (400/502). FastAPI validation errors are 422 with the usual `detail: [...]` list.
* **"Today" is per user.** The dataset ends in 2026, so every user has `as_of` = the date of their latest transaction. All windows (`days`) end at `as_of` unless you pass `as_of=YYYY-MM-DD`. New bank transactions are dated `as_of`.
* Categories: `Groceries, Transport, Dining, Shopping, Bills, Entertainment, Other`.

## 1. System

### `GET /api/features`
Decides what the UI shows. **Hide the AI Insights / AI Chat nav items and cards when the flag is false.**
```json
{"insights": true, "chat": true, "gemini_model": "gemini-2.5-flash", "guard": "jev", "reasons": {},
 "reconcile_interval_seconds": 60, "chat_rate_limit_per_min": 20}
```
Disabled example (no key): `{"insights": false, "chat": false, "gemini_model": null, "guard": null, "reasons": {"insights": "GEMINI_API_KEY is not set", "chat": "missing GEMINI_API_KEY, JEV_BASE_URL/JEV_API_KEY/JEV_MODEL (chat is never shipped without the jev guard)"}, ...}`.
Rules: `insights = GEMINI_API_KEY set`; `chat = GEMINI_API_KEY and JEV_BASE_URL and JEV_API_KEY and JEV_MODEL set`.
When a flag is false, `POST /api/insights/generate`, `GET /api/insights*`, `GET /api/chat/suggestions`, `POST /api/chat`, `GET|DELETE /api/chat/history` return **404 `{"detail":"feature_disabled"}`**. Everything else keeps working.

### `GET /api/meta`
`{"categories":[...], "prices_usd_per_1m_tokens":{"lite":{"input":0.35,"output":1.5},"pro":{"input":3.0,"output":15.0}}, "currency":"USD", "note":"..."}`

### `GET /api/users`
```json
{"users":[{"user_id":"U0001","label":"TC3 sync gap","reason":"sync_failed on 08-24 ...","country":"PL","onboarding_goal":"saving","as_of":"2026-09-14","txn_count":16}]}
```
Showcase users: U0001 (TC3 sync gap), U0002 (TC1 clean), U0037 (TC2 duplicate), U0117 (TC4 wrong category), U0377, U0006, U0047, U0266.

### `GET /api/users/{user_id}/raw-events`
Original Pocket anomaly rows (the "Input" of a test case): `{"user_id":"U0037","events":[{"event_id":"E00492","event_date":"2026-07-28","event_type":"duplicate_transaction","amount_usd":159.98,"merchant":"Mall Shop","category":"Shopping","corrected_category":"","note":"Same bank operation imported twice ...","related_id":"E00491","severity":"high","imported_date":"2026-07-28"}]}`. `event_type` in `duplicate_transaction | sync_failed | category_corrected | support_ticket | budget_alert`.

### `POST /api/demo/reset`
Wipes and reseeds the api DB and restores the bank. `{"status":"ok","users":8,"transactions":123}`. Emits `DEMO_RESET`.

### `GET /api/metrics`
Pitch numbers: `{"chat":{"questions_total":9,"from_default_questions":2,"from_free_text":7,"blocked_by_guard":2,"blocked_by_verdict":{"spam":1,"off_topic":1}},"llm":{"by_kind":{"chat":{"calls":5,"tokens_in":4100,"tokens_out":600,"cost_usd":0.0023},"insight":{...}},"total_cost_usd":0.004,"total_calls":8},"guard_savings":{"gemini_calls_avoided":2,"estimated_cost_avoided_usd":0.0009},"insights_generated":3}`.

## 2. Ledger

### Transaction object
```json
{"id":42,"user_id":"U0002","bank_txn_id":"E90001","event_date":"2026-09-01","amount_usd":12.4,"merchant":"Lidl",
 "category":"Groceries","category_source":"bank","original_category":null,"status":"active","source":"bank",
 "recovered":false,"gap_days":null,"recovered_lag_s":null,"duplicate_of":null,"webhook_hits":1,"note":null,
 "tags":["bank"],"created_at":"2026-12-08T10:00:00+00:00"}
```
* `status`: `active` (counted) | `suspected_duplicate` (excluded, awaiting review) | `duplicate_confirmed` (excluded).
* `source`: `bank` | `manual`. `category_source`: `bank | static | rule | gemini | user | manual | default`.
* `tags` (use these for the status chips): `bank`, `manual`, `recovered` (arrived via reconciliation or imported late: `gap_days` = late days for seeded rows, `recovered_lag_s` = seconds missing for live rows), `suspected_duplicate`, `duplicate_confirmed`, `recategorized` (category differs from `original_category`).
* `webhook_hits`: how many times the bank delivered this id (>1 means exact duplicates were blocked).

### `GET /api/transactions?user_id=&status=&category=&q=&limit=100&offset=0`
`q` matches merchant or bank id. Newest first. → `{"items":[Transaction...],"total":57,"limit":100,"offset":0}`.

### `POST /api/transactions` (manual) → 201 Transaction
`{"user_id":"U0002","amount_usd":9.99,"merchant":"Spotify","category":null,"event_date":null,"note":null}`. `category` optional (auto-categorized when null), `event_date` optional (defaults to `as_of`). Emits `MANUAL_TXN`.

### `PATCH /api/transactions/{id}/category`
Body `{"category":"Shopping"}`. Learns a per-user merchant rule and re-categorizes the user's other transactions of that merchant.
```json
{"transaction":{...},"rule":{"id":3,"user_id":"U0117","merchant":"Allegro","category":"Shopping","origin":"user_correction","learned_from_txn":"E90003","hits":0,"created_at":"...","description":"Allegro -> Shopping, learned from your correction"},
 "rule_created":true,"recategorized":[Transaction...],"recategorized_count":1}
```
Emits `CATEGORY_CORRECTED`, `RULE_LEARNED`, and `RECATEGORIZED` (when others changed).

### `POST /api/transactions/{id}/duplicate`
Body `{"decision":"confirm"|"reject"}` for a `suspected_duplicate` row (else 409 `not_a_suspected_duplicate`). `confirm` = it really is a duplicate (stays excluded). `reject` = real purchase (becomes `active`, counted). → `{"transaction":{...}}`.

### `GET /api/categories?user_id=&days=30`
`{"user_id":"U0117","days":30,"categories":[{"category":"Groceries","amount_usd":192.78,"share_pct":37.3,"txn_count":6,"rules":[Rule...]}, ...]}` (all 7 categories, zero rows included; each category lists the learned rules that point to it).

### `GET /api/rules?user_id=`
`{"user_id":"U0117","rules":[{"id":1,"merchant":"Amazon","category":"Shopping","origin":"seed_correction"|"user_correction","learned_from_txn":"E01590","hits":0,"created_at":"...","description":"Amazon -> Shopping, learned from your correction"}]}`.

## 3. Analytics (only `active` transactions count; quarantined duplicates are excluded)

### `GET /api/analytics/summary?user_id=&days=30&as_of=`
```json
{"user_id":"U0002","as_of":"2026-09-01","days":14,"window":{"from":"2026-08-19","to":"2026-09-01"},
 "total_spend_usd":188.91,"txn_count":6,"avg_daily_usd":13.49,
 "prior":{"from":"2026-08-05","to":"2026-08-18","total_spend_usd":115.17,"txn_count":4},"change_pct":64.0,
 "top_category":"Groceries",
 "by_category":[{"category":"Groceries","amount_usd":67.1,"txn_count":2,"share_pct":35.5,"prior_amount_usd":104.54,"change_pct":-35.8,"benchmark_share_pct":27.9}],
 "excluded_duplicates":{"count":0,"amount_usd":0.0}}
```
`change_pct` is `null` when the prior period is 0. `benchmark_share_pct` = Pocket-wide median share of spend for the category (400 users).

### `GET /api/analytics/by-category?user_id=&days=30&as_of=` → `{"user_id","as_of","days","by_category":[...same rows as above...]}`
### `GET /api/analytics/trend?user_id=&days=30&as_of=` → `{"user_id","as_of","days","series":[{"date":"2026-08-19","amount_usd":50.26,"txn_count":1}, ...]}` (one entry per day, zero days included).

### `GET /api/completeness?user_id=` (Data Trust meter)
Cheap bank probe + ledger counts. Poll it every 3-5 s.
```json
{"user_id":"U0001","status":"partial","score":60,
 "reasons":[{"code":"missing_from_bank","message":"2 bank transactions not received yet (sync gap). Reconciling will recover them."}],
 "missing_txns":2,"suspected_duplicates":0,"bank_txn_count":18,"ledger_txn_count":16}
```
* `status`: `complete` (green) | `partial` (amber: sync gap or unreviewed suspected duplicates) | `stale` (grey: bank unreachable or no successful reconciliation for `max(3x interval, 180s)`).
* reason codes: `missing_from_bank`, `suspected_duplicates`, `stale_reconcile`, `bank_unreachable`.
* `score` 100 minus 20 per missing txn (max 3) minus 10 per suspected duplicate (max 3); stale caps at 50.
* Calling it announces `GAP_DETECTED` once per gap size.

### `GET /api/completeness/all` → `{"users":[<completeness object>...]}` (for status dots in the user switcher).

## 4. Reconciliation

### `POST /api/reconcile` ("Reconcile now") → run object, 200 (409 `reconcile_busy` if another run holds the lock > 15 s)
```json
{"id":17,"trigger":"manual","started_at":"...","finished_at":"...","duration_ms":84,"users_checked":8,
 "missing_found":2,"recovered":2,"suspected_duplicates":0,"extra_in_ledger":0,"status":"ok",
 "details":{"users":[{"user_id":"U0001","missing":2,"recovered":2,"suspected":0,"extra":0}]}}
```
`trigger` = `scheduled | manual | testcase`. `status` = `ok | error`.

### `GET /api/reconcile/status` (countdown)
```json
{"interval_seconds":60,"auto_enabled":true,"next_run_at":"2026-12-08T10:01:00+00:00","seconds_until_next":42,
 "last_success_at":"2026-12-08T10:00:00+00:00","running":false,"last_run":{...run object...}}
```
Render the countdown from `next_run_at` locally; refetch when it reaches 0 or after any event of type `RECONCILED`/`RECONCILE_OK`. When `auto_enabled` is false, `next_run_at` and `seconds_until_next` are `null`.

### `GET /api/reconcile/runs?limit=20` → `{"runs":[run object...]}` newest first.
### `POST /api/reconcile/auto` body `{"enabled":false}` pauses/resumes the periodic job (keeps a gap visible during a demo) → returns the status object (without `last_run`/`running`).

## 5. Chaos panel (proxy to the mock bank)

`POST /api/chaos/{action}` forwards the JSON body to the bank and returns its response. The browser never calls the bank directly.
Every body has `user_id`. Responses always contain `action`, `note`, and `webhook_sent`; `delivery` is the api's answer to the webhook (`{"sent":true,"status_code":200,"response":{...}}`), where `response.result` is one of `stored | duplicate_blocked | suspected_duplicate | ignored_unknown_user`.

| action | body | what happens |
|---|---|---|
| `send-normal` | `{user_id, merchant?, amount_usd?, category?}` | new realistic txn at the bank + signed webhook. Response has `txn` (bank txn: `bank_txn_id, user_id, amount_usd, merchant, category, event_date, created_at`). |
| `send-duplicate` | `{user_id, mode:"exact"\|"fuzzy", bank_txn_id?}` | `exact`: same id re-sent, api blocks it (`DUPLICATE_BLOCKED`). `fuzzy`: new id, same amount/merchant/date, api quarantines it (`SUSPECTED_DUPLICATE`). Default target = the user's latest bank txn. |
| `drop-webhook` | `{user_id, merchant?, amount_usd?, category?, count?:1..10}` | txn(s) booked at the bank but NOT webhooked: a sync gap. Response has `txns[]` and `webhook_sent:false`. |
| `wrong-category` | `{user_id, merchant?, amount_usd?, category?}` | webhook with a wrong bank category (default merchant pool: Allegro/Groceries, Zalando/Bills, Amazon/Entertainment, IKEA/Groceries, Mall Shop/Dining). Response has `correct_category:"Shopping"`. |
| `burst` | `{user_id, count?:5, with_duplicate?:true}` | N normal txns back to back plus one exact duplicate. `delivery_status_codes[]`. |
| `bad-signature` | `{user_id, merchant?, amount_usd?}` | forged webhook, api answers 401, nothing stored; the txn stays at the bank and is recovered by the next reconciliation. |
| `reset` | `{user_id?}` | restore the bank ledger (the api is not touched: use `/api/demo/reset` for both). |

After a chaos call, the pipeline events appear on the SSE stream; refresh transactions/completeness when you see them.

## 6. Events (live pipeline console)

### Event object
```json
{"id":1234,"ts":"2026-12-08T10:00:01.123456+00:00","type":"DUPLICATE_BLOCKED","emoji":"🛡️","user_id":"U0001","level":"info",
 "message":"E90003 already in ledger (seen 2x); nothing stored","data":{"bank_txn_id":"E90003","hits":2}}
```
`level`: `debug | info | warn | error`. `user_id` is `null` for global events. `data.trace_id` ties chat/insight steps together; `data.ms` is a step latency.

### `GET /api/events?limit=100&user_id=&since_id=`
`{"events":[...]}`: newest first without `since_id`; oldest first (ascending) when `since_id` is given. With `user_id`, global events (null user) are included.

### `GET /api/events/stream?user_id=&since_id=` (Server-Sent Events)
* `Content-Type: text/event-stream`. Connect with `new EventSource('/api/events/stream?user_id=U0001')`. It sends `retry: 3000`, then **unnamed** messages (`onmessage`): `id: <event id>` and `data: <Event JSON>`; a `: ping` comment every 15 s.
* With `since_id=N` the backlog of events with id > N is replayed first, then live ones (no duplicates). EventSource reconnects automatically (`Last-Event-ID` is NOT used; track the last id yourself and pass `since_id` if you recreate the source).
* With `user_id`, events for that user and global events are delivered.
* nginx must have buffering off for this path (see section 9).

### Event types
| type | emoji | meaning / `message` example |
|---|---|---|
| `WEBHOOK_RECEIVED` | 📥 | `E09999 $12.40 Lidl` |
| `SIGNATURE_OK` | 🔏 | HMAC verified, timestamp inside the 5 min replay window |
| `SIGNATURE_INVALID` | 🚫 | `rejected: bad_signature` (also `stale_timestamp`, `missing_headers`, `bad_timestamp`); level `error` |
| `TXN_STORED` | 💾 | `E09999 $12.40 Lidl -> Groceries` (`(recovered)` suffix when it came from reconciliation) |
| `CATEGORIZED` | 🏷️ | `Allegro -> Shopping via learned rule (bank said Groceries)` |
| `DUPLICATE_BLOCKED` | 🛡️ | exact duplicate (same bank id), nothing stored |
| `SUSPECTED_DUPLICATE` | 🕵️ | fuzzy duplicate quarantined, excluded from totals (level `warn`) |
| `DUPLICATE_CONFIRMED` / `DUPLICATE_REJECTED` | 🗑️ / ↩️ | user decision |
| `CATEGORY_CORRECTED` / `RULE_LEARNED` / `RECATEGORIZED` | ✏️ / 🎓 / 🔄 | correction flow |
| `MANUAL_TXN` | ➕ | manual transaction added |
| `GAP_DETECTED` | 🔍 | `2 bank transaction(s) missing from ledger (E90001, E90002)` (level `warn`) |
| `RECONCILE_STARTED` | ⏱️ | only for manual/testcase runs (global) |
| `RECONCILED` | 🔁 | per user: `+2 recovered, 0 quarantined` |
| `RECONCILE_OK` | ✔️ | global, level `debug`: scheduled run found nothing (hide or dim it) |
| `LEDGER_EXTRA` / `RECONCILE_ERROR` | ⚠️ / ❌ | ledger has ids the bank does not / bank unreachable |
| `INSIGHT_REQUESTED`, `TRUST_CHECK`, `AGGREGATES_READY`, `GEMINI_CALL`, `FACTCHECK_PASSED`, `FACTCHECK_FAILED`, `REGENERATING`, `FALLBACK_TEMPLATE`, `INSIGHT_READY` | 💡🤝📊🧠✅❎♻️📄💡 | insight pipeline. `GEMINI_CALL` message `812 in/164 out $0.0005`, data has `tokens_in, tokens_out, cost_usd, ms` |
| `CHAT_QUESTION`, `GUARD_PASSED`, `GUARD_BLOCKED`, `GUARD_ERROR`, `INTENT_DETECTED`, `CHAT_ANSWER`, `RATE_LIMITED` | 💬🟢⛔❌🎯💬⏳ | chat pipeline (`GUARD_BLOCKED` message e.g. `spam: matched keyword 'free money' (0 Gemini tokens spent)`) |
| `TESTCASE_STARTED` / `TESTCASE_FINISHED` | 🧪 / 🏁 | test-case runner |
| `DEMO_RESET`, `STARTUP` | 🧹 🚀 | housekeeping |

Suggested UI colors: green = `SIGNATURE_OK, TXN_STORED, RECONCILED, FACTCHECK_PASSED, GUARD_PASSED`; amber = `warn` level; red = `error` level and `FACTCHECK_FAILED`; blue = `GEMINI_CALL`, `CHAT_*`.

The same events are printed to the api container stdout, e.g. `10:00:01 📥 WEBHOOK_RECEIVED U0001 E09999 $12.40 Lidl`.

## 7. AI (404 `feature_disabled` unless enabled, see `GET /api/features`)

### `POST /api/insights/generate`
Body `{"user_id":"U0002","window_days":14,"as_of":null}` (`window_days` 1..90, default 14). Synchronous (about 1-3 s with real Gemini).
```json
{"id":5,"user_id":"U0002","created_at":"...","as_of":"2026-09-01","window_days":14,
 "title":"Groceries leads your spending",
 "text":"You spent $188.91 over the last 14 days. Your top category is Groceries at $67.10 (35.5% of your spending).",
 "amounts_used":[188.91,67.1],
 "completeness":{"status":"complete","score":100,"reasons":[],"missing_txns":0,"suspected_duplicates":0,"bank_txn_count":10,"ledger_txn_count":10,"user_id":"U0002"},
 "warning":null,"verified":true,
 "factcheck":{"passed":true,"checked":[{"kind":"usd","value":188.91,"ok":true}],"mismatches":[],"attempts":1,"used_fallback":false},
 "aggregates":{"total_spend_usd":188.91,"by_category":[...],"...":"the verified facts given to Gemini"},
 "model":"gemini-2.5-flash","tokens_in":812,"tokens_out":164,"cost_usd":0.000530,"latency_ms":950,
 "timeline":[{"step":"INSIGHT_REQUESTED","status":"ok","message":"...","ms":null,"at_ms":2}, ...]}
```
* `warning` is a banner string when completeness is not `complete` ("Partial data: ... may be understated"); show it above the insight, with a "Reconcile now" button.
* `verified` = every $ and % passed the fact-check. `factcheck.attempts` 2 = regenerated once; `used_fallback` true = deterministic template (numbers still verified); `model` is `"template"` when no Gemini call succeeded.
* `timeline[].status`: `ok | warn | error | blocked`. Costs use the case prices (Lite $0.35/$1.50, Pro $3/$15 per 1M tokens).

### `GET /api/insights?user_id=&limit=20` → `{"insights":[...same object without timeline...]}` newest first.
### `GET /api/insights/pocket?user_id=` (before/after)
```json
{"user_id":"U0037","insights":[{"insight_id":"I0036","generated_date":"2026-07-30","insight_type":"saving_goal","window_days":14,
 "category":"Shopping","claimed_amount_usd":319.96,"verified_amount_usd":159.98,"difference_usd":159.98,"matches":false,
 "explanation":"Pocket counted 1 duplicate import(s) worth $159.98.","text":"Redirect 10% of your Shopping spending ($319.96 in 14 days)...",
 "duplicate_rows":["E00492"],"late_import_txns":[]}]}
```

### `GET /api/chat/suggestions?user_id=`
```json
{"user_id":"U0002","top_categories":["Groceries","Transport","Bills"],
 "themes":[{"id":"save_money","title":"Save money","questions":[
   {"id":"save_x","intent":"savings_plan","template":"Where should I spend less to save ${amount}/month?","text":"Where should I spend less to save $20/month?",
    "params":[{"name":"amount","type":"number","label":"Amount per month ($)","default":20,"min":10,"max":5000}]},
   {"id":"save_easy","intent":"savings_plan","template":"What is the easiest way for me to cut spending this month?","text":"What is the easiest way for me to cut spending this month?","params":[]}]},
  {"id":"check_category","title":"Check a category","questions":[{"id":"cat_expensive","intent":"category_cost","template":"Is {category} really expensive for me?","text":"Is Groceries really expensive for me?",
    "params":[{"name":"category","type":"category","label":"Category","default":"Groceries","options":["Groceries","Transport","Dining","Shopping","Bills","Entertainment"]}]}, ...]}]}
```
Themes: `save_money, check_category, trends, subscriptions, budget`. Question ids: `save_x, save_easy, cat_expensive, cat_vs_others, why_top, why_more, where_money, cut_recurring, budget_cat`. Render `text` for no-param questions as a button; for questions with `params` render the `template` with inline inputs (number input for `type:"number"`, select for `type:"category"` using `options`, preselected `default`).

### `POST /api/chat`
Body:
```json
{"user_id":"U0002","message":"Where should I spend less to save $200/month?","source":"default","suggestion_id":"save_x","params":{"amount":200}}
```
`source`: `"default"` (clicked a suggested question) or `"free_text"` (typed). `suggestion_id`/`params` only for defaults (`params`: `amount` number and/or `category`). `message` is 1..500 chars: send the rendered text. Rate limit exceeded → 429 `{"detail":"rate_limited","retry_after_s":23}`.
Response (allowed):
```json
{"blocked":false,"verdict":"allowed","intent":"category_cost","badge":"verified","verified":true,
 "answer":"Groceries cost you $67.10 in the last 30 days ...",
 "completeness":{"status":"complete","score":100,"reasons":[]},
 "numbers_used":[{"label":"amount","value":67.1}],
 "suggested_actions":[{"label":"Show transactions","action":"open_transactions","params":{}},{"label":"Set Groceries budget","action":"set_budget","params":{"category":"Groceries","amount_usd":60.39}}],
 "charts":[{"type":"category_bar","title":"Spending by category (last 30 days)","highlight":["Groceries"],"data":[{"category":"Groceries","amount_usd":67.1,"share_pct":35.5}]}],
 "factcheck":{"passed":true,"checked":[...],"mismatches":[],"attempts":1,"used_fallback":false},
 "meta":{"guard":{"verdict":"allowed","reason":"...","latency_ms":180,"model":"jev"},
         "gemini":{"calls":1,"model":"gemini-2.5-flash","tokens_in":900,"tokens_out":120,"cost_usd":0.000495,"latency_ms":1100},"total_ms":1500},
 "source":"default","timeline":[{"step":"GUARD_PASSED","status":"ok","message":"jev verdict: allowed (180ms)","ms":180,"at_ms":190}, ...],
 "trace_id":"a1b2c3d4","message_id":77}
```
* `answer` is Markdown. If data is not complete, it starts with `**Heads up, your data is partial.** ...` (our caveat, before Gemini's text) and `badge` = `partial_data`.
* `badge`: `verified` (✓ green) | `partial_data` (⚠ amber) | `template` (fact-check failed twice; deterministic answer, numbers still verified) | `blocked`.
* `suggested_actions[].action` is one of `open_transactions` (params: optional `category`) , `set_budget` (params `category`, `amount_usd`), `open_insights`, `reconcile_now` (call `POST /api/reconcile`). At most 4. The UI turns them into chips; `set_budget` is a front-end-only action (no budget endpoint yet).
* `timeline` steps (in order): `CHAT_QUESTION, GUARD_PASSED | GUARD_BLOCKED, INTENT_DETECTED, TRUST_CHECK, AGGREGATES_READY, GEMINI_CALL, FACTCHECK_PASSED | FACTCHECK_FAILED (+ REGENERATING + GEMINI_CALL), FALLBACK_TEMPLATE, CHAT_ANSWER`. Draw the pipeline "jev → data → trust → Gemini → fact-check" from it.
* Blocked by jev (HTTP 200): `{"blocked":true,"verdict":"spam","intent":null,"badge":"blocked","verified":false,"answer":"I can only help with your own spending ...","completeness":null,"numbers_used":[],"suggested_actions":[],"charts":[],"factcheck":null,"meta":{"guard":{"verdict":"spam","reason":"...","latency_ms":120,"model":"jev"},"gemini":{"calls":0,"model":null,"tokens_in":0,"tokens_out":0,"cost_usd":0.0,"latency_ms":0},"total_ms":130},"timeline":[...],"message_id":78}`. `verdict` is one of `spam | inappropriate | off_topic | prompt_injection`, or `guard_unavailable` when jev is unreachable (fail closed). Show a "0 Gemini tokens spent" note.

### `GET /api/chat/history?user_id=&limit=100` → `{"user_id","messages":[{"id","role":"user"|"assistant","content","meta":{...},"created_at"}]}` oldest first. User messages have `meta.source`, `meta.suggestion_id`, `meta.verdict`; assistant messages store `badge, verified, intent, completeness, factcheck, meta, charts, suggested_actions, timeline`.
### `DELETE /api/chat/history?user_id=` → `{"deleted":4}`.

## 8. Test cases (Test Cases page)

### `GET /api/testcases`
`{"testcases":[{"id":"tc1","user_id":"U0002","kind":"data","title":"TC1 - Clean data","summary":"...","needs":null}, ..., {"id":"tc5",...,"kind":"chat","needs":"chat"}]}`. Ids: `tc1` clean, `tc2` duplicate, `tc3` sync gap, `tc4` wrong category, `tc5` chat valid, `tc6` chat spam blocked, `tc7` chat with sync gap. `needs` = feature flag required (`"chat"`).

### `POST /api/testcases/{tc_id}/run`
Takes 1-20 s (it really drives the bank chaos API and the pipeline; the runner resets that user's data first and pauses the periodic reconcile while running). Response:
```json
{"tc_id":"tc2","title":"TC2 - Duplicate charge","user_id":"U0037","status":"passed","error":null,"duration_ms":2300,
 "input":{"description":"...","pocket_insight":{...pocket comparison object...},"raw_anomaly_events":[...raw events...]},
 "actions":[{"call":"bank POST /chaos/send-duplicate","request":{"user_id":"U0037","mode":"exact","bank_txn_id":"E00491"},"response":{...}}],
 "processing":[{"step":1,"type":"WEBHOOK_RECEIVED","emoji":"📥","message":"E00491 $159.98 Mall Shop","ts":"...","level":"info","data":{}}],
 "output":{"pocket_original":{"insight_id":"I0036","claimed_usd":319.96},"verified":{"amount_usd":159.98,"as_of":"2026-07-30","window_days":14},"...":"case specific"},
 "checks":[{"name":"Exact duplicate blocked","expected":"duplicate_blocked","actual":"duplicate_blocked","passed":true}]}
```
`status`: `passed | failed | error | skipped` (`skipped` with `"reason":"feature_disabled"` for chat cases when chat is off; then `input/processing/output/checks/actions` are empty). `input` has a different shape per case but always `description`; `output` is case specific (documented in `docs/TEST_CASES.md`); `insight` objects inside `output` are the same shape as `POST /api/insights/generate` (or `{"skipped":"feature_disabled"}`); chat cases put the full `POST /api/chat` response under `output.response` (tc7: `before_reconcile`, `after_reconcile`). Render `input → processing → output`, with `checks` as a green/red checklist.

## 9. Web container expectations (services/web)

* `services/web/Dockerfile`: multi-stage: `node:20-alpine` build (`npm ci && npm run build`, output `dist/`), then `nginx:1.27-alpine` serving `dist/` with `nginx.conf`. Run as non-root if practical, `EXPOSE 3000`, add a `HEALTHCHECK` (`wget -qO- http://127.0.0.1:3000/ || exit 1`).
* `docker-compose.yml` already defines `web`: `build: ./services/web`, `ports: "3000:3000"`, `depends_on: api (healthy)`.
* `nginx.conf` (listen **3000**):
```nginx
server {
  listen 3000;
  root /usr/share/nginx/html;
  index index.html;

  location /api/ {
    proxy_pass http://api:8000;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header Connection "";
    proxy_read_timeout 120s;          # insight / chat calls
  }
  location /api/events/stream {       # SSE: no buffering, long-lived
    proxy_pass http://api:8000;
    proxy_http_version 1.1;
    proxy_set_header Connection "";
    proxy_buffering off;
    proxy_cache off;
    chunked_transfer_encoding off;
    proxy_read_timeout 1h;
    add_header X-Accel-Buffering no;
  }
  location /webhooks/ { proxy_pass http://api:8000; }   # lets you curl the webhook through :3000 if wanted
  location / { try_files $uri /index.html; }            # SPA fallback
}
```
(The `/api/events/stream` location is more specific than `/api/`, so nginx picks it for SSE.) The browser uses relative URLs only (`fetch('/api/...')`, `new EventSource('/api/events/stream')`); in Vite dev set a proxy for `/api` to `http://localhost:8000`. The Gemini key never reaches the browser.

## 10. Bank webhook (for reference, called by the bank)

`POST /webhooks/bank`, headers `X-Bank-Timestamp: <unix seconds>`, `X-Bank-Signature: hex(HMAC_SHA256(secret, timestamp + "." + raw_body))`; body:
`{"event":"transaction.created","bank_txn_id":"E90001","user_id":"U0001","amount_usd":12.4,"merchant":"Lidl","category":"Groceries","event_date":"2026-09-14","booked_at":"2026-12-08T10:00:00+00:00"}`.
Responses: 200 `{"result":"stored"|"duplicate_blocked"|"suspected_duplicate"|"ignored_unknown_user","txn_id":42,...}`; 401 `{"detail":"bad_signature"|"stale_timestamp"|"missing_headers"|"bad_timestamp"}`; 422 `{"detail":"invalid_payload"}`. Replay window 300 s. Mock bank (dev only): `GET http://localhost:8081/accounts/{user_id}/transactions?since=ISO`, `GET /accounts/{user_id}/head`, `/docs`.
