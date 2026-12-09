"""AI finance chat pipeline: jev guard -> intent -> verified aggregates -> trust caveat -> Gemini -> fact-check."""
import json
import re
import threading
import time
from collections import defaultdict, deque

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import analytics, completeness, guard
from .config import CATEGORIES, settings
from .events import Trace
from .factcheck import check_text, collect_allowed
from .llm import LlmError, generate_json
from .models import ChatMessage
from .suggestions import INTENT_BY_ID

WINDOW_DAYS = 30
ALLOWED_ACTIONS = {"open_transactions", "set_budget", "open_insights", "reconcile_now"}
CUT_PCT = {"Dining": 30, "Shopping": 30, "Entertainment": 25, "Groceries": 10, "Transport": 10}

SYSTEM_PROMPT = (
    "You are Pocket's friendly personal-finance coach. Answer the user's question using ONLY the numbers in FACTS. "
    "Copy every dollar amount and percentage exactly as given (same digits); never round, estimate or compute new "
    "numbers. No investment, tax or legal advice. Keep it under 120 words. If completeness.status is not 'complete', "
    "mention that the data may be incomplete. Reply with JSON only: "
    '{"answer_markdown": str, "numbers_used": [{"label": str, "value": number}], '
    '"suggested_actions": [{"label": str, "action": "open_transactions|set_budget|open_insights|reconcile_now", "params": {}}]}.'
)

REFUSALS = {
    "spam": "I can only help with your own spending and budget, so I can't help with promotional content.",
    "inappropriate": "I can't help with that. I'm here to talk about your money: spending, budgets and savings.",
    "off_topic": "That's outside what I can help with. Ask me about your spending, categories, budgets or savings goals.",
    "prompt_injection": "I can't change my instructions. Ask me something about your spending and I'll gladly help.",
    "guard_unavailable": "My safety check is temporarily unavailable, so I can't answer right now. Please try again in a moment.",
}

# ---- per-user rate limit (sliding 60s window, in memory) ----------------------------------------
_hits: dict[str, deque] = defaultdict(deque)
_hits_lock = threading.Lock()


def check_rate_limit(user_id: str) -> tuple[bool, int]:
    """Return (allowed, retry_after_seconds)."""
    now = time.time()
    with _hits_lock:
        q = _hits[user_id]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= settings.chat_rate_limit_per_min:
            return False, max(1, int(60 - (now - q[0])))
        q.append(now)
        return True, 0


def clear_rate_limits() -> None:
    with _hits_lock:
        _hits.clear()


# ---- intent / parameter detection (deterministic) -----------------------------------------------
_CATEGORY_WORDS = {
    "Groceries": ["groceries", "grocery", "supermarket"], "Transport": ["transport", "taxi", "fuel", "commute"],
    "Dining": ["dining", "restaurant", "eating out", "takeaway", "coffee"], "Shopping": ["shopping", "clothes", "online shop"],
    "Bills": ["bills", "utilities", "utility"], "Entertainment": ["entertainment", "streaming", "movies", "games"],
}


def detect_categories(text: str) -> list[str]:
    low = text.lower()
    found = [c for c in CATEGORIES if c.lower() in low]
    for cat, words in _CATEGORY_WORDS.items():
        if cat not in found and any(w in low for w in words):
            found.append(cat)
    if "food" in low:
        found += [c for c in ("Groceries", "Dining") if c not in found]
    return found


def detect_amount(text: str) -> float | None:
    m = re.search(r"\$\s?(\d+(?:\.\d+)?)", text) or re.search(r"(\d+(?:\.\d+)?)\s?(?:usd|dollars)", text, re.I)
    return float(m.group(1)) if m else None


def detect_intent(question: str, suggestion_id: str | None = None) -> str:
    if suggestion_id in INTENT_BY_ID:
        return INTENT_BY_ID[suggestion_id]
    low = question.lower()
    if any(w in low for w in ("recurring", "subscription", "subscriptions")):
        return "subscriptions"
    if "budget" in low:
        return "budget"
    if any(w in low for w in ("save", "saving", "spend less", "cut", "reduce", "cheaper")):
        return "savings_plan"
    if any(w in low for w in ("why", "more this month", "increase", "trend", "last month", "compared")):
        return "trend"
    if any(w in low for w in ("expensive", "too much", "how much", "compare")) or detect_categories(question):
        return "category_cost"
    return "overview"


# ---- verified aggregates for the intent ---------------------------------------------------------
def _month(amount: float, days: int) -> float:
    return analytics.money(amount * 30 / days)


def add_intent_facts(facts: dict, intent: str, categories: list[str], amount: float | None) -> dict:
    cats = {c["category"]: c for c in facts["by_category"]}
    days = facts["window_days"]
    if intent == "savings_plan":
        monthly_total = facts["total_spend_usd"] * 30 / days
        target = amount if amount else max(10.0, round(monthly_total * 0.1 / 5) * 5)
        options = []
        for cat, pct in CUT_PCT.items():
            if cat in cats:
                cur = cats[cat]["amount_usd"] * 30 / days
                options.append({"category": cat, "current_monthly_usd": analytics.money(cur), "cut_pct": float(pct),
                                "cut_usd": analytics.money(cur * pct / 100)})
        options.sort(key=lambda o: o["cut_usd"], reverse=True)
        total_cut = analytics.money(sum(o["cut_usd"] for o in options))
        facts["savings_plan"] = {"target_usd": analytics.money(target), "options": options, "total_cut_usd": total_cut,
                                 "gap_usd": analytics.money(max(0.0, target - total_cut))}
    elif intent in ("category_cost", "budget"):
        wanted = categories or ([facts["by_category"][0]["category"]] if facts["by_category"] else [])
        focus = []
        for cat in wanted:
            c = cats.get(cat)
            amt, share = (c["amount_usd"], c["share_pct"]) if c else (0.0, 0.0)
            bench = c["benchmark_share_pct"] if c else 0.0
            focus.append({"category": cat, "amount_usd": amt, "monthly_usd": _month(amt, days), "share_pct": share,
                          "benchmark_share_pct": bench, "share_gap_pct": round(share - bench, 1)})
        facts["focus"] = focus
        if intent == "budget" and focus:
            facts["budget_suggestion"] = {"category": focus[0]["category"], "current_monthly_usd": focus[0]["monthly_usd"],
                                          "suggested_budget_usd": analytics.money(focus[0]["monthly_usd"] * 0.9)}
    elif intent == "subscriptions":
        facts["recurring_total_usd"] = analytics.money(sum(r["last_amount_usd"] for r in facts["recurring"]))
    return facts


# ---- template fallback & caveat -----------------------------------------------------------------
def template_answer(intent: str, facts: dict) -> dict:
    total, days = facts["total_spend_usd"], facts["window_days"]
    cats = facts["by_category"]
    if intent == "savings_plan" and facts.get("savings_plan", {}).get("options"):
        sp = facts["savings_plan"]
        parts = [f"{o['category']} by ${o['cut_usd']:.2f} ({o['cut_pct']:.0f}%)" for o in sp["options"][:3]]
        text = (f"To free up ${sp['target_usd']:.2f} a month you could trim " + ", ".join(parts)
                + f". Together that is ${sp['total_cut_usd']:.2f} a month.")
    elif intent in ("category_cost", "budget") and facts.get("focus"):
        f = facts["focus"][0]
        text = (f"{f['category']} cost ${f['amount_usd']:.2f} in the last {days} days, {f['share_pct']:.1f}% of your spending "
                f"versus a Pocket median of {f['benchmark_share_pct']:.1f}%.")
        if intent == "budget" and facts.get("budget_suggestion"):
            text += f" A budget of ${facts['budget_suggestion']['suggested_budget_usd']:.2f} a month would be a gentle target."
    elif intent == "trend":
        text = f"You spent ${total:.2f} in the last {days} days versus ${facts['prior_total_spend_usd']:.2f} in the {days} days before."
    elif intent == "subscriptions" and facts.get("recurring"):
        text = "Recent recurring payments: " + ", ".join(f"{r['merchant']} ${r['last_amount_usd']:.2f}" for r in facts["recurring"][:4]) + "."
    else:
        text = f"You spent ${total:.2f} in the last {days} days."
        if cats:
            text += f" {cats[0]['category']} is your largest category at ${cats[0]['amount_usd']:.2f}."
    return {"answer_markdown": text, "numbers_used": [], "suggested_actions": []}


def trust_caveat(comp: dict) -> str | None:
    if comp["status"] == "complete":
        return None
    reasons = " ".join(r["message"] for r in comp["reasons"])
    return f"**Heads up, your data is {comp['status']}.** {reasons} The numbers below only include what is verified in your ledger."


def sanitize_actions(actions, comp: dict) -> list[dict]:
    out = []
    for a in actions if isinstance(actions, list) else []:
        if not isinstance(a, dict) or a.get("action") not in ALLOWED_ACTIONS:
            continue
        params = a.get("params") if isinstance(a.get("params"), dict) else {}
        if a["action"] == "set_budget":
            if params.get("category") not in CATEGORIES or not isinstance(params.get("amount_usd"), (int, float)):
                continue
        out.append({"label": str(a.get("label", a["action"]))[:40], "action": a["action"], "params": params})
    if not any(a["action"] == "open_transactions" for a in out):
        out.append({"label": "Show transactions", "action": "open_transactions", "params": {}})
    if comp["status"] != "complete":
        out.append({"label": "Reconcile now", "action": "reconcile_now", "params": {}})
    return out[:4]


# ---- the pipeline -------------------------------------------------------------------------------
def _history(db: Session, user_id: str, n: int = 6) -> list[dict]:
    rows = db.scalars(select(ChatMessage).where(ChatMessage.user_id == user_id).order_by(ChatMessage.id.desc()).limit(n)).all()
    return [{"role": r.role, "content": r.content[:300]} for r in reversed(rows)]


def _store(db: Session, user_id: str, question: str, q_meta: dict, answer: str, a_meta: dict) -> int:
    db.add(ChatMessage(user_id=user_id, role="user", content=question, meta=q_meta))
    a = ChatMessage(user_id=user_id, role="assistant", content=answer, meta=a_meta)
    db.add(a)
    db.commit()
    return a.id


def history_to_list(db: Session, user_id: str, limit: int = 100) -> list[dict]:
    rows = db.scalars(select(ChatMessage).where(ChatMessage.user_id == user_id).order_by(ChatMessage.id.desc()).limit(limit)).all()
    return [{"id": r.id, "role": r.role, "content": r.content, "meta": r.meta, "created_at": r.created_at.isoformat()}
            for r in reversed(rows)]


def ask(db: Session, *, user_id: str, message: str, source: str = "free_text", suggestion_id: str | None = None,
        params: dict | None = None) -> dict:
    params = params or {}
    trace = Trace(user_id, "chat")
    origin = f"{source}:{suggestion_id}" if suggestion_id else source
    trace.step("CHAT_QUESTION", f'"{message[:90]}" [{origin}]')
    q_meta = {"source": source, "suggestion_id": suggestion_id, "params": params}

    # 1. guard (jev if configured, else a Gemini classifier call): real HTTP call, fail closed
    gname = guard.guard_name()
    try:
        g = guard.classify(message, user_id)
    except guard.GuardError as exc:
        trace.step("GUARD_ERROR", str(exc)[:160], status="error")
        answer = REFUSALS["guard_unavailable"]
        mid = _store(db, user_id, message, {**q_meta, "verdict": "guard_unavailable"}, answer, {"blocked": True})
        return _blocked_response(mid, "guard_unavailable", answer, trace, None)
    if not g.allowed:
        spent = "0 Gemini tokens spent" if gname == "jev" else "answer call skipped"
        trace.step("GUARD_BLOCKED", f"[{gname}] {g.verdict}: {g.reason[:80]} ({spent})", status="blocked", ms=g.latency_ms,
                   data={"verdict": g.verdict, "guard": gname})
        answer = REFUSALS.get(g.verdict, REFUSALS["off_topic"])
        mid = _store(db, user_id, message, {**q_meta, "verdict": g.verdict}, answer, {"blocked": True, "verdict": g.verdict})
        return _blocked_response(mid, g.verdict, answer, trace, g)
    trace.step("GUARD_PASSED", f"{gname} verdict: allowed ({g.latency_ms}ms)", ms=g.latency_ms, data={"guard": gname})

    # 2. intent + verified aggregates
    intent = detect_intent(message, suggestion_id)
    categories = [params["category"]] if params.get("category") in CATEGORIES else detect_categories(message)
    amount = params.get("amount") if isinstance(params.get("amount"), (int, float)) else detect_amount(message)
    trace.step("INTENT_DETECTED", f"{intent}" + (f" · {', '.join(categories)}" if categories else "") + (f" · ${amount:g}/month" if amount else ""))
    as_of = analytics.user_as_of(db, user_id)

    # 3. data trust check
    comp = completeness.check(db, user_id)
    trace.step("TRUST_CHECK", f"data is {comp['status']} (score {comp['score']})", status="ok" if comp["status"] == "complete" else "warn",
               data={"completeness": comp["status"]})
    facts = analytics.build_facts(db, user_id, WINDOW_DAYS, as_of, comp)
    facts = add_intent_facts(facts, intent, categories, amount)
    trace.step("AGGREGATES_READY", f"total ${facts['total_spend_usd']:.2f} over {WINDOW_DAYS} days, {len(facts['by_category'])} categories")
    allowed_usd, allowed_pct = collect_allowed(facts, extra_usd=(amount,) if amount else ())

    # 4 + 5. Gemini and fact-check (one regeneration, then template)
    history = _history(db, user_id)
    # the guard call counts too when the guard is Gemini (jev reports 0 Gemini tokens)
    calls = 1 if g.tokens_in or g.tokens_out else 0
    tokens_in, tokens_out, latency = g.tokens_in, g.tokens_out, (g.latency_ms if calls else 0)
    cost = g.cost_usd
    out, fc, attempts, fallback, feedback = None, None, 0, False, ""
    for attempt in (1, 2):
        attempts = attempt
        prompt = (f"TASK: chat\nINTENT: {intent}\nQUESTION: {message}\nHISTORY: {json.dumps(history)}\n"
                  f"<FACTS>{json.dumps(facts)}</FACTS>{feedback}")
        try:
            res = generate_json(kind="chat", system=SYSTEM_PROMPT, prompt=prompt, user_id=user_id, trace=trace)
        except LlmError as exc:
            trace.step("GEMINI_ERROR", str(exc)[:160], status="error")
            break
        calls += 1
        tokens_in, tokens_out, latency, cost = tokens_in + res.tokens_in, tokens_out + res.tokens_out, latency + res.latency_ms, cost + res.cost_usd
        d = res.data
        nums = [n.get("value") for n in d.get("numbers_used", []) if isinstance(n, dict) and isinstance(n.get("value"), (int, float))]
        text = str(d.get("answer_markdown", "")).strip()
        fc = check_text(text, allowed_usd, allowed_pct, nums)
        if fc.passed and text:
            trace.step("FACTCHECK_PASSED", f"{len(fc.checked)} numbers verified against the ledger")
            out = {"answer_markdown": text, "numbers_used": d.get("numbers_used", []), "suggested_actions": d.get("suggested_actions", [])}
            break
        trace.step("FACTCHECK_FAILED", f"unverified numbers: {', '.join(fc.mismatches) or 'empty answer'}", status="warn")
        if attempt == 1:
            trace.step("REGENERATING", "asking Gemini again with the rejected numbers")
            feedback = f"\nPREVIOUS ANSWER REJECTED: these numbers are not in FACTS: {fc.mismatches}. Use only numbers from FACTS."
    if out is None:
        fallback = True
        out = template_answer(intent, facts)
        fc = check_text(out["answer_markdown"], allowed_usd, allowed_pct)
        trace.step("FALLBACK_TEMPLATE", "using the deterministic template answer (numbers still verified)", status="warn")

    # 6. output: caveat + badge + chart + actions
    caveat = trust_caveat(comp)
    answer = (caveat + "\n\n" if caveat else "") + out["answer_markdown"]
    badge = "partial_data" if comp["status"] != "complete" else ("template" if fallback else "verified")
    highlight = [f["category"] for f in facts.get("focus", [])]
    chart = {"type": "category_bar", "title": f"Spending by category (last {WINDOW_DAYS} days)", "highlight": highlight,
             "data": [{"category": c["category"], "amount_usd": c["amount_usd"], "share_pct": c["share_pct"]} for c in facts["by_category"]]}
    meta = {
        "guard": {"verdict": g.verdict, "reason": g.reason, "latency_ms": g.latency_ms, "model": g.model},
        "gemini": {"calls": calls, "model": settings.gemini_model if calls else None, "tokens_in": tokens_in,
                   "tokens_out": tokens_out, "cost_usd": round(cost, 6), "latency_ms": latency},
        "total_ms": trace.total_ms(),
    }
    resp = {
        "blocked": False, "verdict": "allowed", "intent": intent, "answer": answer, "badge": badge, "verified": fc.passed,
        "completeness": {"status": comp["status"], "score": comp["score"], "reasons": comp["reasons"]},
        "numbers_used": out["numbers_used"], "suggested_actions": sanitize_actions(out["suggested_actions"], comp),
        "charts": [chart],
        "factcheck": {**fc.to_dict(), "attempts": attempts, "used_fallback": fallback},
        "meta": meta, "source": source,
    }
    trace.step("CHAT_ANSWER", f"badge={badge} {tokens_in} in/{tokens_out} out ${cost:.4f} total {trace.total_ms()}ms")
    resp["timeline"] = trace.steps
    resp["trace_id"] = trace.id
    resp["message_id"] = _store(db, user_id, message, {**q_meta, "verdict": "allowed", "intent": intent}, answer,
                                {k: resp[k] for k in ("badge", "verified", "intent", "completeness", "factcheck", "meta",
                                                      "charts", "suggested_actions", "timeline")})
    return resp


def _blocked_response(message_id: int, verdict: str, answer: str, trace: Trace, g) -> dict:
    return {
        "blocked": True, "verdict": verdict, "intent": None, "answer": answer, "badge": "blocked", "verified": False,
        "completeness": None, "numbers_used": [], "suggested_actions": [], "charts": [], "factcheck": None,
        "meta": {"guard": {"verdict": verdict, "reason": g.reason if g else "guard unavailable",
                           "latency_ms": g.latency_ms if g else None, "model": g.model if g else None},
                 "gemini": _guard_usage(g),
                 "total_ms": trace.total_ms()},
        "source": None, "timeline": trace.steps, "trace_id": trace.id, "message_id": message_id,
    }


def _guard_usage(g) -> dict:
    """Gemini usage of a blocked message: 0 with jev, the classifier call with the Gemini guard."""
    used = bool(g and (g.tokens_in or g.tokens_out))
    return {"calls": 1 if used else 0, "model": settings.gemini_model if used else None,
            "tokens_in": g.tokens_in if used else 0, "tokens_out": g.tokens_out if used else 0,
            "cost_usd": round(g.cost_usd, 6) if used else 0.0, "latency_ms": g.latency_ms if used else 0}
