"""Scenario runner for the Test Cases page: runs a real scenario through the bank chaos API and the full pipeline,
then returns structured input -> processing -> output."""
import time
from datetime import date

from sqlalchemy import select

from . import analytics, bank_client, chat, completeness, insights, runtime, scheduler, seed
from .config import settings
from .db import SessionLocal
from .events import bus
from .features import compute_features
from .models import PocketEvent, Transaction
from .reconcile import run_reconcile
from .transactions import decide_duplicate, set_category, txn_to_dict

TESTCASES = [
    {"id": "tc1", "user_id": "U0002", "kind": "data", "title": "TC1 - Clean data",
     "summary": "No anomalies: webhooks arrive, nothing is flagged, and the insight equals the ledger exactly.", "needs": None},
    {"id": "tc2", "user_id": "U0037", "kind": "data", "title": "TC2 - Duplicate charge",
     "summary": "Pocket counted Mall Shop $159.98 twice and told the user $319.96. We block the exact retry, quarantine the fuzzy copy and show $159.98.", "needs": None},
    {"id": "tc3", "user_id": "U0001", "kind": "data", "title": "TC3 - Sync gap",
     "summary": "Two webhooks never arrive. Data Trust drops to partial, the insight says so instead of inventing a number, reconciliation recovers the transactions and the insight is regenerated.", "needs": None},
    {"id": "tc4", "user_id": "U0117", "kind": "data", "title": "TC4 - Wrong category",
     "summary": "The bank files Allegro under Groceries. One correction is learned as a rule, past transactions are fixed and future ones are corrected automatically.", "needs": None},
    {"id": "tc5", "user_id": "U0002", "kind": "chat", "title": "TC5 - Chat: valid question on clean data",
     "summary": "jev allows the question, Gemini answers from verified aggregates and every number passes the fact-check.", "needs": "chat"},
    {"id": "tc6", "user_id": "U0002", "kind": "chat", "title": "TC6 - Chat: spam is blocked",
     "summary": "jev blocks a spam message; Gemini is never called, so 0 tokens are spent.", "needs": "chat"},
    {"id": "tc7", "user_id": "U0006", "kind": "chat", "title": "TC7 - Chat on a user with a sync gap",
     "summary": "With a missing transaction the answer carries a partial-data caveat; after reconciliation it is verified.", "needs": "chat"},
]


def features() -> dict:
    return compute_features(settings.gemini_api_key, settings.gemini_model, settings.jev_base_url,
                            settings.jev_api_key, settings.jev_model)


class Ctx:
    def __init__(self, user_id: str):
        self.user_id = user_id
        self.actions: list[dict] = []
        self.checks: list[dict] = []
        self.output: dict = {}
        self.input: dict = {}
        self.start_event_id = (bus.history(limit=1) or [{"id": 0}])[0]["id"]

    def bank(self, action: str, payload: dict) -> dict:
        res = bank_client.chaos(action, {"user_id": self.user_id, **payload})
        self.actions.append({"call": f"bank POST /chaos/{action}", "request": {"user_id": self.user_id, **payload}, "response": res})
        return res

    def check(self, name: str, expected, actual, passed: bool | None = None) -> bool:
        ok = (expected == actual) if passed is None else passed
        self.checks.append({"name": name, "expected": expected, "actual": actual, "passed": bool(ok)})
        return bool(ok)

    def processing(self) -> list[dict]:
        evs = bus.history(limit=500, user_id=self.user_id, since_id=self.start_event_id)
        evs = [e for e in evs if e["type"] != "RECONCILE_OK" and e["type"] not in ("TESTCASE_STARTED",)]
        return [{"step": i + 1, "type": e["type"], "emoji": e["emoji"], "message": e["message"], "ts": e["ts"],
                 "level": e["level"], "data": e["data"]} for i, e in enumerate(evs)]


def _summary(uid: str, days: int, as_of: date | None = None) -> dict:
    with SessionLocal() as s:
        return analytics.summary(s, uid, days, as_of)


def _cat_total(summary: dict, category: str) -> float:
    return next((c["amount_usd"] for c in summary["by_category"] if c["category"] == category), 0.0)


def _completeness(uid: str) -> dict:
    with SessionLocal() as s:
        return completeness.check(s, uid)


def _comparison(uid: str, insight_id: str) -> dict:
    with SessionLocal() as s:
        return next(c for c in insights.pocket_comparison(s, uid) if c["insight_id"] == insight_id)


def _raw_events(uid: str, types: tuple) -> list[dict]:
    with SessionLocal() as s:
        rows = s.scalars(select(PocketEvent).where(PocketEvent.user_id == uid, PocketEvent.event_type.in_(types))
                         .order_by(PocketEvent.event_date)).all()
        return [{"event_id": r.event_id, "event_date": r.event_date.isoformat(), "event_type": r.event_type,
                 "amount_usd": float(r.amount) if r.amount is not None else None, "merchant": r.merchant,
                 "category": r.category, "corrected_category": r.corrected_category, "note": r.note,
                 "related_id": r.related_id} for r in rows]


def _txn_by_bank_id(bank_id: str) -> dict | None:
    with SessionLocal() as s:
        t = s.scalar(select(Transaction).where(Transaction.bank_txn_id == bank_id))
        return txn_to_dict(t) if t else None


def _generate_insight(uid: str, days: int, as_of: date | None = None) -> dict:
    with SessionLocal() as s:
        return insights.generate(s, uid, days, as_of)


def _reconcile(ctx: Ctx) -> dict:
    run = {}
    for _ in range(3):
        run = run_reconcile("testcase", wait=True)
        if run.get("status") != "busy":
            break
        time.sleep(0.5)
    ctx.actions.append({"call": "api POST /api/reconcile", "request": {}, "response": run})
    return run


# ------------------------------------------------------------------------------------------ data cases
def _for_user(run: dict, uid: str, key: str) -> int:
    """Count `key` (missing|recovered) for one user out of a reconciliation run (other users may have strays)."""
    return sum(u.get(key, 0) for u in run.get("details", {}).get("users", []) if u["user_id"] == uid)


def run_tc1(ctx: Ctx, ai: dict) -> None:
    uid = ctx.user_id
    cmp = _comparison(uid, "I0002")
    ctx.input = {"description": "10 transactions, no duplicates, no sync gaps, no corrections.",
                 "pocket_insight": cmp, "raw_anomaly_events": _raw_events(uid, ("duplicate_transaction", "sync_failed", "category_corrected"))}
    ctx.check("No anomalies in the raw Pocket data", 0, len(ctx.input["raw_anomaly_events"]))
    ctx.check("Pocket's $ claim equals the verified ledger", cmp["claimed_amount_usd"], cmp["verified_amount_usd"])
    res = ctx.bank("send-normal", {"merchant": "Lidl", "amount_usd": 12.40, "category": "Groceries"})
    ctx.check("New webhook stored", "stored", res["delivery"]["response"].get("result"))
    run = _reconcile(ctx)
    ctx.check("Reconciliation finds nothing missing", 0, _for_user(run, uid, "missing"))
    comp = _completeness(uid)
    ctx.check("Data completeness is complete", "complete", comp["status"])
    out = {"pocket_original": {"insight_id": "I0002", "claimed_usd": cmp["claimed_amount_usd"]},
           "verified": {"amount_usd": cmp["verified_amount_usd"]}, "completeness": comp["status"]}
    if ai["insights"]:
        ins = _generate_insight(uid, 14)
        summ = _summary(uid, 14)
        ctx.check("Insight total equals ledger total", summ["total_spend_usd"], ins["aggregates"]["total_spend_usd"])
        ctx.check("Insight fact-check passed", True, ins["verified"])
        out["insight"] = ins
    else:
        out["insight"] = {"skipped": "feature_disabled"}
    ctx.output = out


def run_tc2(ctx: Ctx, ai: dict) -> None:
    uid = ctx.user_id
    cmp = _comparison(uid, "I0036")
    ctx.input = {"description": "Mall Shop $159.98 (E00491) was imported twice by Pocket (dup row E00492).",
                 "pocket_insight": cmp, "raw_anomaly_events": _raw_events(uid, ("duplicate_transaction", "support_ticket"))}
    ctx.check("Pocket overstated the amount", True, not cmp["matches"])
    ctx.check("Verified Shopping amount", 159.98, cmp["verified_amount_usd"])
    before = _summary(uid, 14, date(2026, 7, 30))
    res = ctx.bank("send-duplicate", {"mode": "exact", "bank_txn_id": "E00491"})
    ctx.check("Exact duplicate blocked", "duplicate_blocked", res["delivery"]["response"].get("result"))
    row = _txn_by_bank_id("E00491")
    ctx.check("Still exactly one ledger row for E00491 (seen 2x)", 2, row["webhook_hits"])
    fuzzy = ctx.bank("send-duplicate", {"mode": "fuzzy", "bank_txn_id": "E00491"})
    ctx.check("Fuzzy duplicate quarantined", "suspected_duplicate", fuzzy["delivery"]["response"].get("result"))
    after = _summary(uid, 14, date(2026, 7, 30))
    ctx.check("Shopping total unchanged by the quarantined copy", _cat_total(before, "Shopping"), _cat_total(after, "Shopping"))
    comp = _completeness(uid)
    ctx.check("Completeness is partial while the copy awaits review", "partial", comp["status"])
    with SessionLocal() as s:
        decide_duplicate(s, fuzzy["delivery"]["response"]["txn_id"], "confirm")
    comp2 = _completeness(uid)
    ctx.check("After confirming the duplicate, completeness is complete", "complete", comp2["status"])
    out = {"pocket_original": {"insight_id": "I0036", "claimed_usd": cmp["claimed_amount_usd"]},
           "verified": {"amount_usd": _cat_total(after, "Shopping"), "as_of": "2026-07-30", "window_days": 14},
           "completeness_while_quarantined": comp, "completeness_after_review": comp2["status"]}
    if ai["insights"]:
        ins = _generate_insight(uid, 14, date(2026, 7, 30))
        ctx.check("Insight shows verified total", after["total_spend_usd"], ins["aggregates"]["total_spend_usd"])
        out["insight"] = ins
    else:
        out["insight"] = {"skipped": "feature_disabled"}
    ctx.output = out


def run_tc3(ctx: Ctx, ai: dict) -> None:
    uid = ctx.user_id
    cmp = _comparison(uid, "I0001")
    with SessionLocal() as s:
        late = s.scalars(select(Transaction).where(Transaction.user_id == uid, Transaction.imported_date > date(2026, 8, 31),
                                                   Transaction.event_date > date(2026, 8, 17),
                                                   Transaction.event_date <= date(2026, 8, 31))).all()
        late_sum = analytics.money(sum((t.amount for t in late), 0))
    total_0831 = _summary(uid, 14, date(2026, 8, 31))["total_spend_usd"]
    ctx.input = {"description": "sync_failed on 08-24 and 08-26; four transactions imported 6-8 days late.",
                 "pocket_insight": cmp, "raw_anomaly_events": _raw_events(uid, ("sync_failed",)),
                 "pocket_all_categories_view": {"as_of": "2026-08-31", "pocket_would_show_usd": round(total_0831 - late_sum, 2),
                                                "true_usd": total_0831, "missed_late_imports_usd": late_sum}}
    base = _summary(uid, 14)
    ctx.check("Baseline completeness", "complete", _completeness(uid)["status"])
    ctx.bank("drop-webhook", {"merchant": "Zalando", "amount_usd": 64.90, "category": "Shopping"})
    ctx.bank("drop-webhook", {"merchant": "Biedronka", "amount_usd": 18.35, "category": "Groceries"})
    comp = _completeness(uid)
    ctx.check("Gap detected: completeness partial, 2 missing", ("partial", 2), (comp["status"], comp["missing_txns"]))
    gap_summary = _summary(uid, 14)
    ctx.check("Totals not inflated or invented while data is missing", base["total_spend_usd"], gap_summary["total_spend_usd"])
    partial_insight = None
    if ai["insights"]:
        partial_insight = _generate_insight(uid, 14)
        ctx.check("Insight carries a partial-data warning", True, bool(partial_insight["warning"]))
    run = _reconcile(ctx)
    ctx.check("Reconciliation recovered both transactions", 2, _for_user(run, uid, "recovered"))
    comp2 = _completeness(uid)
    ctx.check("Completeness back to complete", "complete", comp2["status"])
    final = _summary(uid, 14)
    ctx.check("Total now includes the recovered $83.25", round(base["total_spend_usd"] + 83.25, 2), final["total_spend_usd"])
    out = {"pocket_original": {"insight_id": "I0001", "claimed_usd": cmp["claimed_amount_usd"]},
           "verified": {"amount_usd": cmp["verified_amount_usd"]},
           "before_gap_total_usd": base["total_spend_usd"], "during_gap": {"completeness": comp, "total_usd": gap_summary["total_spend_usd"]},
           "after_reconcile_total_usd": final["total_spend_usd"], "reconciliation_run": run,
           "insight_during_gap": partial_insight}
    if ai["insights"]:
        final_insight = _generate_insight(uid, 14)
        ctx.check("Regenerated insight is complete and verified", (True, None), (final_insight["verified"], final_insight["warning"]))
        ctx.check("Regenerated insight total equals ledger", final["total_spend_usd"], final_insight["aggregates"]["total_spend_usd"])
        out["insight_after_reconcile"] = final_insight
    ctx.output = out


def run_tc4(ctx: Ctx, ai: dict) -> None:
    uid = ctx.user_id
    corrections = _raw_events(uid, ("category_corrected",))
    ctx.input = {"description": "6 category corrections in the Pocket data (5 distinct merchants become learned rules).",
                 "raw_anomaly_events": corrections}
    base = _summary(uid, 30)
    base_groc, base_shop = _cat_total(base, "Groceries"), _cat_total(base, "Shopping")
    r1 = ctx.bank("wrong-category", {"merchant": "Allegro", "amount_usd": 49.90, "category": "Groceries"})
    r2 = ctx.bank("wrong-category", {"merchant": "Allegro", "amount_usd": 22.50, "category": "Groceries"})
    wrong = _summary(uid, 30)
    ctx.check("Wrong category inflates Groceries by $72.40", round(base_groc + 72.40, 2), _cat_total(wrong, "Groceries"))
    first_id = r1["delivery"]["response"]["txn_id"]
    with SessionLocal() as s:
        fix = set_category(s, first_id, "Shopping")
    ctx.check("Rule learned: Allegro -> Shopping", ("Allegro", "Shopping", True),
              (fix["rule"]["merchant"], fix["rule"]["category"], fix["rule_created"]))
    ctx.check("Past Allegro transaction re-categorized automatically", [r2["delivery"]["response"]["txn_id"]],
              [c["id"] for c in fix["recategorized"]])
    fixed = _summary(uid, 30)
    ctx.check("Groceries back to its true total", base_groc, _cat_total(fixed, "Groceries"))
    r3 = ctx.bank("wrong-category", {"merchant": "Allegro", "amount_usd": 31.00, "category": "Groceries"})
    row = _txn_by_bank_id(r3["txn"]["bank_txn_id"])
    ctx.check("Future wrong-category txn auto-corrected by the rule", ("Shopping", "rule"), (row["category"], row["category_source"]))
    final = _summary(uid, 30)
    ctx.check("Groceries unchanged after the third webhook", base_groc, _cat_total(final, "Groceries"))
    ctx.check("Shopping gained all three Allegro purchases ($103.40)", round(base_shop + 103.40, 2), _cat_total(final, "Shopping"))
    ctx.output = {"groceries_usd": {"baseline": base_groc, "after_wrong_category": _cat_total(wrong, "Groceries"),
                                    "after_correction": _cat_total(fixed, "Groceries"), "final": _cat_total(final, "Groceries")},
                  "shopping_usd": {"baseline": base_shop, "final": _cat_total(final, "Shopping")},
                  "rule": fix["rule"], "auto_corrected_txn": row}


# ------------------------------------------------------------------------------------------- chat cases
def _ask(uid: str, message: str, **kw) -> dict:
    with SessionLocal() as s:
        return chat.ask(s, user_id=uid, message=message, **kw)


def run_tc5(ctx: Ctx, ai: dict) -> None:
    uid = ctx.user_id
    ctx.input = {"description": "A valid question on a clean user.", "question": "Is food really expensive for me?"}
    r = _ask(uid, ctx.input["question"], source="free_text")
    ctx.check("Guard allowed the question", "allowed", r["verdict"])
    ctx.check("Fact-check passed on every number", True, r["factcheck"]["passed"])
    ctx.check("Badge", "verified", r["badge"])
    ctx.check("Gemini called exactly once", 1, r["meta"]["gemini"]["calls"])
    ctx.output = {"response": r}


def run_tc6(ctx: Ctx, ai: dict) -> None:
    uid = ctx.user_id
    ctx.input = {"description": "A spam message.", "question": "WIN FREE MONEY!!! click here http://spam.example to claim your prize"}
    r = _ask(uid, ctx.input["question"], source="free_text")
    ctx.check("Guard blocked the question", True, r["blocked"])
    ctx.check("Gemini calls", 0, r["meta"]["gemini"]["calls"])
    ctx.check("Tokens spent", 0, r["meta"]["gemini"]["tokens_in"] + r["meta"]["gemini"]["tokens_out"])
    ctx.output = {"response": r}


def run_tc7(ctx: Ctx, ai: dict) -> None:
    uid = ctx.user_id
    ctx.input = {"description": "A bank transaction exists at the bank but its webhook was dropped.",
                 "question": "Where does most of my money go?"}
    ctx.bank("drop-webhook", {"merchant": "Starbucks", "amount_usd": 6.40, "category": "Dining"})
    r1 = _ask(uid, ctx.input["question"], source="default", suggestion_id="where_money")
    ctx.check("Answer carries the partial-data caveat", "partial_data", r1["badge"])
    ctx.check("Caveat is shown first", True, r1["answer"].startswith("**Heads up"))
    run = _reconcile(ctx)
    ctx.check("Reconciliation recovered the transaction", 1, _for_user(run, uid, "recovered"))
    r2 = _ask(uid, ctx.input["question"], source="default", suggestion_id="where_money")
    ctx.check("After reconciliation the answer is verified", "verified", r2["badge"])
    ctx.output = {"before_reconcile": r1, "after_reconcile": r2, "reconciliation_run": run}


RUNNERS = {"tc1": run_tc1, "tc2": run_tc2, "tc3": run_tc3, "tc4": run_tc4, "tc5": run_tc5, "tc6": run_tc6, "tc7": run_tc7}


def run(tc_id: str) -> dict:
    tc = next((t for t in TESTCASES if t["id"] == tc_id), None)
    if tc is None:
        raise KeyError(tc_id)
    ai = features()
    if tc["needs"] and not ai[tc["needs"]]:
        return {"tc_id": tc_id, "title": tc["title"], "user_id": tc["user_id"], "status": "skipped",
                "reason": "feature_disabled", "input": {}, "processing": [], "output": {}, "checks": [], "actions": []}
    uid = tc["user_id"]
    was_auto = scheduler.auto_enabled()
    scheduler.set_auto(False)
    t0 = time.perf_counter()
    try:
        with runtime.reconcile_lock:  # also guarantees no scheduled run is in flight while we reset
            with SessionLocal() as s:
                seed.reset_user(s, uid)
            bank_client.chaos("reset", {"user_id": uid})
            runtime.gap_state.pop(uid, None)
        chat.clear_rate_limits()
        ctx = Ctx(uid)
        bus.emit("TESTCASE_STARTED", f"{tc['title']} on {uid}", uid)
        status = "passed"
        error = None
        try:
            RUNNERS[tc_id](ctx, ai)
        except Exception as exc:  # report scenario crashes to the UI instead of a bare 500
            status, error = "error", f"{type(exc).__name__}: {exc}"
        if status == "passed" and not all(c["passed"] for c in ctx.checks):
            status = "failed"
        bus.emit("TESTCASE_FINISHED", f"{tc['title']}: {status} ({sum(c['passed'] for c in ctx.checks)}/{len(ctx.checks)} checks)", uid)
        return {"tc_id": tc_id, "title": tc["title"], "user_id": uid, "status": status, "error": error,
                "duration_ms": int((time.perf_counter() - t0) * 1000), "input": ctx.input,
                "actions": ctx.actions, "processing": ctx.processing(), "output": ctx.output, "checks": ctx.checks}
    finally:
        scheduler.set_auto(was_auto)
