"""Grounded AI insights: verified aggregates -> Gemini -> fact-check -> (regenerate once) -> template fallback."""
import json
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import analytics, completeness
from .config import settings
from .events import Trace
from .factcheck import check_text, collect_allowed
from .llm import LlmError, generate_json
from .models import Insight, PocketEvent, PocketInsight, Transaction

SYSTEM_PROMPT = (
    "You are Pocket's finance assistant. Write ONE short spending insight for the user (title + at most two sentences). "
    "RULES: use ONLY numbers that appear in FACTS; copy every dollar amount and percentage exactly as given, never round, "
    "never compute new totals. No investment advice. If completeness.status is not 'complete', say plainly that the "
    'numbers may be incomplete. Reply with JSON only: {"title": str, "text": str, "amounts_used": [numbers copied from FACTS]}.'
)


def template_insight(facts: dict) -> dict:
    """Deterministic fallback built only from verified numbers."""
    total, days, cats = facts["total_spend_usd"], facts["window_days"], facts["by_category"]
    if not cats:
        return {"title": "No spending yet", "text": f"No spending was recorded in the last {days} days.", "amounts_used": [total]}
    top = cats[0]
    return {"title": f"{top['category']} leads your spending",
            "text": (f"You spent ${total:.2f} in the last {days} days. {top['category']} was your largest category at "
                     f"${top['amount_usd']:.2f} ({top['share_pct']:.1f}% of spending)."),
            "amounts_used": [total, top["amount_usd"]]}


def insight_to_dict(i: Insight, timeline: list | None = None) -> dict:
    d = {"id": i.id, "user_id": i.user_id, "created_at": i.created_at.isoformat(), "as_of": i.as_of.isoformat(),
         "window_days": i.window_days, "title": i.title, "text": i.text, "amounts_used": i.amounts_used,
         "completeness": i.completeness, "warning": i.warning, "verified": i.verified, "factcheck": i.factcheck,
         "aggregates": i.aggregates, "model": i.model, "tokens_in": i.tokens_in, "tokens_out": i.tokens_out,
         "cost_usd": float(i.cost_usd), "latency_ms": i.latency_ms}
    if timeline is not None:
        d["timeline"] = timeline
    return d


def generate(db: Session, user_id: str, window_days: int = 14, as_of: date | None = None) -> dict:
    as_of = as_of or analytics.user_as_of(db, user_id)
    trace = Trace(user_id, "insight")
    trace.step("INSIGHT_REQUESTED", f"{window_days}-day insight as of {as_of}")

    comp = completeness.check(db, user_id)
    trace.step("TRUST_CHECK", f"data is {comp['status']} (score {comp['score']})",
               status="ok" if comp["status"] == "complete" else "warn", data={"completeness": comp["status"]})
    facts = analytics.build_facts(db, user_id, window_days, as_of, comp)
    trace.step("AGGREGATES_READY", f"total ${facts['total_spend_usd']:.2f} across {len(facts['by_category'])} categories")
    allowed_usd, allowed_pct = collect_allowed(facts)

    tokens_in = tokens_out = latency = 0
    cost = 0.0
    out, fc, attempts, fallback, feedback = None, None, 0, False, ""
    for attempt in (1, 2):
        attempts = attempt
        prompt = f"TASK: insight\nWINDOW_DAYS: {window_days}\n<FACTS>{json.dumps(facts)}</FACTS>{feedback}"
        try:
            res = generate_json(kind="insight", system=SYSTEM_PROMPT, prompt=prompt, user_id=user_id, trace=trace)
        except LlmError as exc:
            trace.step("GEMINI_ERROR", str(exc)[:160], status="error")
            break
        tokens_in, tokens_out, latency, cost = tokens_in + res.tokens_in, tokens_out + res.tokens_out, latency + res.latency_ms, cost + res.cost_usd
        candidate = {"title": str(res.data.get("title", "")), "text": str(res.data.get("text", "")),
                     "amounts_used": [x for x in res.data.get("amounts_used", []) if isinstance(x, (int, float))]}
        fc = check_text(candidate["title"] + " " + candidate["text"], allowed_usd, allowed_pct, candidate["amounts_used"])
        if fc.passed and candidate["text"]:
            trace.step("FACTCHECK_PASSED", f"{len(fc.checked)} numbers verified against the ledger")
            out = candidate
            break
        trace.step("FACTCHECK_FAILED", f"unverified numbers: {', '.join(fc.mismatches) or 'empty text'}", status="warn")
        if attempt == 1:
            trace.step("REGENERATING", "asking Gemini again with the rejected numbers")
            feedback = f"\nPREVIOUS ANSWER REJECTED: these numbers are not in FACTS: {fc.mismatches}. Use only numbers from FACTS."
    if out is None:
        fallback = True
        out = template_insight(facts)
        fc = check_text(out["title"] + " " + out["text"], allowed_usd, allowed_pct, out["amounts_used"])
        trace.step("FALLBACK_TEMPLATE", "using the deterministic template (numbers still verified)", status="warn")

    warning = None
    if comp["status"] != "complete":
        warning = "Partial data: " + " ".join(r["message"] for r in comp["reasons"]) + " Numbers are verified against what the ledger holds and may be understated."
    row = Insight(user_id=user_id, as_of=as_of, window_days=window_days, title=out["title"][:160], text=out["text"],
                  amounts_used=out["amounts_used"], completeness=comp, warning=warning, verified=fc.passed,
                  factcheck={**fc.to_dict(), "attempts": attempts, "used_fallback": fallback}, aggregates=facts,
                  model=settings.gemini_model if not fallback or tokens_in else "template", tokens_in=tokens_in,
                  tokens_out=tokens_out, cost_usd=round(cost, 6), latency_ms=latency)
    db.add(row)
    db.commit()
    trace.step("INSIGHT_READY", f"insight #{row.id} verified={row.verified} cost ${cost:.4f}")
    return insight_to_dict(row, trace.steps)


def pocket_comparison(db: Session, user_id: str) -> list[dict]:
    """For each original Pocket insight: what it claimed vs what the verified ledger says for the same window."""
    out = []
    for p in db.scalars(select(PocketInsight).where(PocketInsight.user_id == user_id).order_by(PocketInsight.generated_date)).all():
        start, end = analytics.window(p.generated_date, p.window_days)
        q = select(Transaction).where(Transaction.user_id == user_id, Transaction.status == "active",
                                      Transaction.event_date >= start, Transaction.event_date <= end)
        if p.category != "All categories":
            q = q.where(Transaction.category == p.category)
        txns = db.scalars(q).all()
        verified = sum((t.amount for t in txns), 0)
        late = [t for t in txns if t.imported_date and t.imported_date > p.generated_date]
        late_sum = sum((t.amount for t in late), 0)
        dq = select(PocketEvent).where(PocketEvent.user_id == user_id, PocketEvent.event_type == "duplicate_transaction",
                                       PocketEvent.event_date >= start, PocketEvent.event_date <= end,
                                       PocketEvent.imported_date <= p.generated_date)  # the bogus copy was already imported
        if p.category != "All categories":
            dq = dq.where(PocketEvent.category == p.category)
        dups = db.scalars(dq).all()
        dup_sum = sum((d.amount or 0 for d in dups), 0)
        claimed = float(p.claimed_amount)
        v = analytics.money(verified)
        notes = []
        if dups:
            notes.append(f"counted {len(dups)} duplicate import(s) worth ${analytics.money(dup_sum):.2f}")
        if late:
            notes.append(f"missed {len(late)} late-imported transaction(s) worth ${analytics.money(late_sum):.2f}")
        out.append({"insight_id": p.insight_id, "generated_date": p.generated_date.isoformat(), "insight_type": p.insight_type,
                    "window_days": p.window_days, "category": p.category, "claimed_amount_usd": claimed,
                    "verified_amount_usd": v, "difference_usd": round(claimed - v, 2), "matches": abs(claimed - v) < 0.02,
                    "explanation": "Pocket " + " and ".join(notes) + "." if notes else "Claimed amount matches the ledger.",
                    "text": p.insight_text, "duplicate_rows": [d.event_id for d in dups], "late_import_txns": [t.bank_txn_id for t in late]})
    return out
