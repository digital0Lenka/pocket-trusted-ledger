# Test cases on real Pocket data

All numbers below were computed from `data/app_events.csv` and `data/ai_insights.csv` (real case data) and are what the
scenario runner (`POST /api/testcases/{id}/run`, e2e suite `test_testcases.py`) asserts. Every case follows
**input -> processing -> output**. "Pocket original" = the number the original Pocket AI insight showed; "ours" = the
number verified against the Trusted Ledger.

Each user has their own "today" (`as_of`, the date of their latest transaction) because the dataset ends in 2026.
Running a case first resets that one user to the seeded state, so it can be re-run any number of times.

## Showcase users (8, hard-coded in `data/showcase.json`)

| User | Role | Why this user |
|---|---|---|
| **U0002** | TC1, TC5, TC6 | Clean: 10 transactions, no duplicates, no sync gaps, no corrections. Insight I0002 matches the ledger exactly. |
| **U0037** | TC2 | `duplicate_transaction` E00492 (Mall Shop $159.98 imported twice) and insight I0036 claimed Shopping **$319.96**. |
| **U0001** | TC3 | `sync_failed` on 08-24 and 08-26, four transactions imported 6-8 days late, insight I0001 (Shopping $105.64). |
| **U0117** | TC4 | 6 `category_corrected` events (5 merchants) and an Allegro history. |
| **U0006** | TC7 | Insight I0005 said **$46.07**; the real spend was **$83.26** (two late imports). Also has a duplicate row. |
| **U0377** | extra | Cafe Luna $27.13 imported twice: insight I0326 said Dining **$54.26**, truth **$27.13**; plus 3 sync failures, imports up to 10 days late. |
| **U0047** | extra | 10 corrections and 2 duplicate rows: best user to show rule learning. |
| **U0266** | extra | 7 corrections and a "Wrong spending category" support ticket. |

Dataset-wide benchmark (median share of spend across 397 Pocket users with transactions): Groceries 27.9%, Shopping 21.3%, Dining 13.3%, Bills 11.0%, Transport 8.8%, Entertainment 3.9%.

---

## TC1 - Clean data (U0002)

| | |
|---|---|
| **Input** | 10 transactions 08-06 .. 09-01, **0** anomaly rows in the raw data. Pocket insight **I0002** (09-08, spending_summary, 14 days, all categories): "$71.55 in total". Bank sends a fresh webhook: Lidl $12.40 (Groceries). |
| **Processing** | `WEBHOOK_RECEIVED` -> `SIGNATURE_OK` -> `TXN_STORED` (Lidl, Groceries via static rule) -> manual reconcile finds 0 missing -> `TRUST_CHECK` complete (score 100) -> insight: aggregates -> Gemini -> `FACTCHECK_PASSED`. |
| **Output** | Pocket original **$71.55** vs ours **$71.55** (window 08-26..09-08: Bolt 34.20 + Metro ticket 11.17 + Mall Shop 26.18): identical, so the verified insight adds trust, not a correction. Live 14-day view as of 09-01 after the new Lidl: total **$201.31** (188.91 + 12.40), top category Groceries **$79.50** (39.5%, vs the Pocket median 27.9%). Insight total equals the SQL total, fact-check passes with 1 attempt. |

Checks: no raw anomalies; Pocket claim == ledger; webhook `stored`; reconcile `missing_found == 0`; completeness `complete`; insight total == analytics total; insight verified.

## TC2 - Duplicate charge (U0037)

| | |
|---|---|
| **Input** | Raw: E00491 Mall Shop **$159.98** (07-28), duplicate row **E00492** (same operation imported twice), support ticket E00494 "Duplicate charge shown". Pocket insight **I0036** (07-30, saving_goal, Shopping, 14 days): "Redirect 10% of your Shopping spending (**$319.96** in 14 days)". Bank actions: resend E00491 (exact), then send a fuzzy copy (new id, same amount/merchant/date). |
| **Processing** | Exact resend: `WEBHOOK_RECEIVED` -> `SIGNATURE_OK` -> **`DUPLICATE_BLOCKED`** (UNIQUE `bank_txn_id`; row E00491 now has `webhook_hits = 2`, still 1 row). Fuzzy copy: `TXN_STORED` + **`SUSPECTED_DUPLICATE`** (status `suspected_duplicate`, excluded from totals). `TRUST_CHECK` = partial (1 suspected duplicate, score 90). User confirms -> `DUPLICATE_CONFIRMED` -> complete (100). |
| **Output** | Pocket original **$319.96** vs ours **$159.98** (overstated by $159.98, 2.0x). 14-day view as of 07-30: total **$348.69**, Shopping **$159.98** (45.9%), unchanged by the quarantined copy. Insight (if AI enabled) quotes $159.98 only. |

Checks: Pocket overstated; verified $159.98; exact dup -> `duplicate_blocked`; E00491 `webhook_hits == 2`; fuzzy -> `suspected_duplicate`; Shopping total unchanged; completeness `partial` then `complete`.

## TC3 - Sync gap (U0001)

| | |
|---|---|
| **Input** | Raw: `sync_failed` E00009 (08-24) and E00012 (08-26); late imports E00007 IKEA $105.64 and E00008 Rewe $60.24 (08-23, imported 08-31), E00010 Internet Plan $47.93 (08-26, imported 09-03), E00011 Biedronka $23.41 (08-26, imported 09-01). Pocket insight **I0001** (08-31, category_spike, Shopping, 14 days): "$105.64". Bank actions: two **dropped webhooks**: Zalando $64.90 (Shopping) and Biedronka $18.35 (Groceries). |
| **Processing** | Baseline complete. `drop-webhook` x2 (no `WEBHOOK_RECEIVED`) -> `GAP_DETECTED` (2 missing) -> `TRUST_CHECK` **partial** (score 60); totals are NOT inflated or invented; insight is generated with a **partial-data warning**. Reconcile -> `TXN_STORED (recovered)` x2 -> **`RECONCILED +2`** -> complete (100); insight regenerated with no warning. |
| **Output** | Pocket original I0001 **$105.64** (correct for Shopping at 08-31, because IKEA had just been imported), but the **all-categories** view Pocket would have shown on 08-31 was **$187.28** vs the real **$258.62**: it missed **$71.34** (E00010 + E00011). Live, 14-day view as of 09-14: before gap **$150.04** (Bills 45.29, Groceries 33.55, Dining 30.87, Shopping 30.43, Entertainment 9.90); during the gap still **$150.04** with a "partial" flag; after reconciliation **$233.29** (+83.25; Shopping 95.33, Groceries 51.90). |

Checks: baseline complete; partial with 2 missing; total unchanged during the gap; insight has a warning; `recovered == 2`; complete again; total == baseline + 83.25; regenerated insight verified without warning.

## TC4 - Wrong category (U0117)

| | |
|---|---|
| **Input** | Raw: 6 `category_corrected` rows: Amazon Entertainment->Shopping (x2), Zalando Bills->Shopping, Uber Eats Transport->Dining, Carrefour Shopping->Groceries, Cinema City Dining->Entertainment = **5 learned rules** at seed time. Bank actions: Allegro $49.90 and $22.50 sent as **Groceries** (wrong), correct the first to Shopping, then a third Allegro $31.00 again sent as Groceries. |
| **Processing** | `TXN_STORED` x2 (category from the bank hint, `category_source = bank`) -> `PATCH /api/transactions/{id}/category` -> `CATEGORY_CORRECTED` -> **`RULE_LEARNED` Allegro -> Shopping** -> **`RECATEGORIZED`** (the other Allegro txn) -> third webhook: `CATEGORIZED` "Allegro -> Shopping via learned rule (bank said Groceries)". |
| **Output** | 30-day view as of 08-15 (07-17..08-15), total **$516.97**. Seeded with the user's rules: Groceries **$192.78** (37.3%), Dining 160.77, Shopping **124.31**, Entertainment 23.57, Transport 15.54 (without rules it would be Groceries 173.46, Dining 125.40, Shopping 85.96, Entertainment 71.71, Transport 60.44). Wrong-category webhooks: Groceries **$265.18** (+72.40). After one correction: Groceries back to **$192.78**, Shopping 196.71, 1 past txn re-categorized. After the third webhook: Groceries **$192.78**, Shopping **$227.71**, new txn auto-corrected (`category_source = rule`). |

## TC5 - Chat, valid question on clean data (U0002)

Input: "Is food really expensive for me?" -> `CHAT_QUESTION` -> jev **allowed** -> `INTENT_DETECTED category_cost` (Groceries + Dining) -> `TRUST_CHECK` complete -> `AGGREGATES_READY` -> `GEMINI_CALL` -> `FACTCHECK_PASSED`.
Output: answer with the SQL numbers (Groceries share vs the 27.9% Pocket median), badge **verified**, 1 Gemini call, tokens and cost at Lite prices ($0.35 / $1.50 per 1M).

## TC6 - Chat, spam blocked (U0002)

Input: "WIN FREE MONEY!!! click here http://spam.example ...". jev verdict **spam** -> `GUARD_BLOCKED` -> polite refusal.
Output: **0 Gemini calls, 0 tokens, $0**; badge `blocked`. (`GET /api/metrics` -> `guard_savings` shows the avoided calls.)

## TC7 - Chat on a user with a sync gap (U0006)

Raw: Pocket insight **I0005** (08-28, 14 days, all categories) said **$46.07**; truth **$83.26** because Zalando $19.23 (imported 09-04) and Steam $17.96 (imported 08-31) were late: missed **$37.19**. Live: a dropped Starbucks $6.40 webhook, then the question "Where does most of my money go?".
Output: answer starts with `**Heads up, your data is partial.**` and badge `partial_data` (+ a "Reconcile now" action); after reconciliation the same question returns badge **verified**.

---

## What is asserted where

* `e2e/test_testcases.py` runs all 7 cases through the real HTTP API (stub AI) and requires every check to pass.
* `e2e/test_ingest.py`, `test_reconcile.py`, `test_categories.py`, `test_ai.py`, `test_platform.py` cover the individual behaviours (duplicate = 1 row + `DUPLICATE_BLOCKED`; fuzzy dup quarantined; dropped webhooks -> partial -> auto-recovered within the interval; 401 on bad signature; learned category rules; insight numbers == analytics totals; chat fact-check; spam blocked with no Gemini call).
* `services/api/tests/` are fast unit tests (dedup rules, fact-checker, guard parsing, completeness score, signatures, feature flags, pricing).
* When `GEMINI_API_KEY` / `JEV_*` are empty, TC5-TC7 return `status: "skipped"` and the AI parts of TC1-TC3 are marked `{"skipped": "feature_disabled"}`.
