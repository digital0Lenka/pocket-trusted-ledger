"""HTTP routes. Everything is under /api except the bank webhook (see webhook.py)."""
import asyncio
import json
import time
from datetime import date

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import analytics, bank_client, chat, completeness, insights, runtime, scheduler, seed, suggestions, testcases, transactions
from .config import CATEGORIES, PRICE_LITE, PRICE_PRO, settings
from .db import get_db
from .events import bus
from .features import compute_features
from .models import ChatMessage, Insight, LlmCall, PocketEvent, ReconciliationRun, Rule, Transaction, User
from .reconcile import announce_gap, run_reconcile, run_to_dict
from .schemas import AutoReq, CategoryReq, ChatReq, DuplicateDecisionReq, InsightReq, ManualTxnReq

router = APIRouter(prefix="/api")


def feats() -> dict:
    return compute_features(settings.gemini_api_key, settings.gemini_model, settings.jev_base_url,
                            settings.jev_api_key, settings.jev_model)


def require_feature(name: str):
    def dep():
        if not feats()[name]:
            raise HTTPException(404, "feature_disabled")
    return dep


def user_or_404(db: Session, user_id: str) -> User:
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(404, "unknown_user")
    return u


# ----------------------------------------------------------------------------------------- system
@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/features")
def features():
    f = feats()
    return {**f, "reconcile_interval_seconds": settings.reconcile_interval_seconds,
            "chat_rate_limit_per_min": settings.chat_rate_limit_per_min}


@router.get("/meta")
def meta():
    return {"categories": CATEGORIES, "prices_usd_per_1m_tokens": {"lite": {"input": PRICE_LITE[0], "output": PRICE_LITE[1]},
                                                                   "pro": {"input": PRICE_PRO[0], "output": PRICE_PRO[1]}},
            "currency": "USD", "note": "Each user has their own 'today' (as_of): the date of their latest transaction in the dataset."}


@router.get("/users")
def users(db: Session = Depends(get_db)):
    counts = dict(db.execute(select(Transaction.user_id, func.count()).group_by(Transaction.user_id)).all())
    return {"users": [{"user_id": u.user_id, "label": u.label, "reason": u.reason, "country": u.country,
                       "onboarding_goal": u.onboarding_goal, "as_of": u.as_of.isoformat(),
                       "txn_count": counts.get(u.user_id, 0)} for u in db.scalars(select(User).order_by(User.user_id)).all()]}


@router.get("/users/{user_id}/raw-events")
def raw_events(user_id: str, db: Session = Depends(get_db)):
    """Original Pocket anomaly rows (duplicates, sync failures, corrections, tickets) for the Input panel."""
    user_or_404(db, user_id)
    rows = db.scalars(select(PocketEvent).where(PocketEvent.user_id == user_id).order_by(PocketEvent.event_date)).all()
    return {"user_id": user_id, "events": [{
        "event_id": r.event_id, "event_date": r.event_date.isoformat(), "event_type": r.event_type,
        "amount_usd": float(r.amount) if r.amount is not None else None, "merchant": r.merchant, "category": r.category,
        "corrected_category": r.corrected_category, "note": r.note, "related_id": r.related_id, "severity": r.severity,
        "imported_date": r.imported_date.isoformat() if r.imported_date else None} for r in rows]}


# --------------------------------------------------------------------------------- transactions
@router.get("/transactions")
def list_transactions(user_id: str, status: str | None = None, category: str | None = None, q: str | None = None,
                      limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    user_or_404(db, user_id)
    return transactions.list_transactions(db, user_id, status, category, q, limit, offset)


@router.post("/transactions", status_code=201)
def add_manual(req: ManualTxnReq, db: Session = Depends(get_db)):
    try:
        return transactions.create_manual(db, req.user_id, req.amount_usd, req.merchant, req.category, req.event_date, req.note)
    except transactions.TxnError as e:
        raise HTTPException(e.status, e.detail)


@router.patch("/transactions/{txn_id}/category")
def patch_category(txn_id: int, req: CategoryReq, db: Session = Depends(get_db)):
    try:
        return transactions.set_category(db, txn_id, req.category)
    except transactions.TxnError as e:
        raise HTTPException(e.status, e.detail)


@router.post("/transactions/{txn_id}/duplicate")
def duplicate_decision(txn_id: int, req: DuplicateDecisionReq, db: Session = Depends(get_db)):
    try:
        return transactions.decide_duplicate(db, txn_id, req.decision)
    except transactions.TxnError as e:
        raise HTTPException(e.status, e.detail)


@router.get("/categories")
def categories(user_id: str, days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db)):
    user_or_404(db, user_id)
    spend = {c["category"]: c for c in analytics.by_category(db, user_id, days, analytics.user_as_of(db, user_id))}
    rules = db.scalars(select(Rule).where(Rule.user_id == user_id)).all()
    return {"user_id": user_id, "days": days, "categories": [
        {"category": c, "amount_usd": spend.get(c, {}).get("amount_usd", 0.0), "share_pct": spend.get(c, {}).get("share_pct", 0.0),
         "txn_count": spend.get(c, {}).get("txn_count", 0),
         "rules": [transactions.rule_to_dict(r) for r in rules if r.category == c]} for c in CATEGORIES]}


@router.get("/rules")
def rules(user_id: str, db: Session = Depends(get_db)):
    user_or_404(db, user_id)
    rows = db.scalars(select(Rule).where(Rule.user_id == user_id).order_by(Rule.created_at.desc(), Rule.id.desc())).all()
    return {"user_id": user_id, "rules": [transactions.rule_to_dict(r) for r in rows]}


# --------------------------------------------------------------------------------------- analytics
def _as_of(db: Session, user_id: str, as_of: date | None) -> date:
    user_or_404(db, user_id)
    return as_of or analytics.user_as_of(db, user_id)


@router.get("/analytics/summary")
def analytics_summary(user_id: str, days: int = Query(30, ge=1, le=365), as_of: date | None = None, db: Session = Depends(get_db)):
    return analytics.summary(db, user_id, days, _as_of(db, user_id, as_of))


@router.get("/analytics/by-category")
def analytics_by_category(user_id: str, days: int = Query(30, ge=1, le=365), as_of: date | None = None, db: Session = Depends(get_db)):
    d = _as_of(db, user_id, as_of)
    return {"user_id": user_id, "as_of": d.isoformat(), "days": days, "by_category": analytics.by_category(db, user_id, days, d)}


@router.get("/analytics/trend")
def analytics_trend(user_id: str, days: int = Query(30, ge=1, le=365), as_of: date | None = None, db: Session = Depends(get_db)):
    return analytics.trend(db, user_id, days, _as_of(db, user_id, as_of))


@router.get("/completeness/all")
def completeness_all(db: Session = Depends(get_db)):
    ids = db.scalars(select(User.user_id).order_by(User.user_id)).all()
    return {"users": [completeness.check(db, uid) for uid in ids]}


@router.get("/completeness")
def completeness_one(user_id: str, db: Session = Depends(get_db)):
    user_or_404(db, user_id)
    res = completeness.check(db, user_id)
    announce_gap(user_id, res["missing_txns"])
    return res


# -------------------------------------------------------------------------------- reconciliation
@router.post("/reconcile")
def reconcile_now():
    res = run_reconcile("manual", wait=True)
    if res.get("status") == "busy":
        raise HTTPException(409, "reconcile_busy")
    return res


@router.get("/reconcile/status")
def reconcile_status(db: Session = Depends(get_db)):
    last = db.scalar(select(ReconciliationRun).order_by(ReconciliationRun.id.desc()).limit(1))
    return {**scheduler.status(), "running": runtime.reconcile_lock.locked(), "last_run": run_to_dict(last) if last else None}


@router.get("/reconcile/runs")
def reconcile_runs(limit: int = Query(20, ge=1, le=200), db: Session = Depends(get_db)):
    rows = db.scalars(select(ReconciliationRun).order_by(ReconciliationRun.id.desc()).limit(limit)).all()
    return {"runs": [run_to_dict(r) for r in rows]}


@router.post("/reconcile/auto")
def reconcile_auto(req: AutoReq):
    """Pause / resume the periodic job (handy to keep a gap visible while demoing)."""
    scheduler.set_auto(req.enabled)
    return scheduler.status()


# ---------------------------------------------------------------------------------------- events
@router.get("/events")
def events(limit: int = Query(100, ge=1, le=1000), user_id: str | None = None, since_id: int | None = None):
    return {"events": bus.history(limit, user_id, since_id)}


@router.get("/events/stream")
async def events_stream(request: Request, user_id: str | None = None, since_id: int | None = None):
    """Server-Sent Events. Unnamed events; each `data:` line is one JSON event (see docs/API.md)."""
    queue = bus.subscribe()

    async def gen():
        last = since_id or 0
        try:
            yield "retry: 3000\n\n"
            if since_id is not None:
                for ev in await run_in_threadpool(bus.history, 1000, user_id, since_id):
                    last = max(last, ev["id"])
                    yield f"id: {ev['id']}\ndata: {json.dumps(ev)}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    continue
                if ev["id"] <= last or (user_id and ev["user_id"] not in (None, user_id)):
                    continue
                last = ev["id"]
                yield f"id: {ev['id']}\ndata: {json.dumps(ev)}\n\n"
        finally:
            bus.unsubscribe(queue)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


# ------------------------------------------------------------------------------- chaos + demo
@router.post("/chaos/{action}")
def chaos(action: str, payload: dict = Body(default={})):
    """Proxy to the mock bank's chaos panel (the browser never talks to the bank directly)."""
    try:
        return bank_client.chaos(action, payload)
    except bank_client.BankError as e:
        raise HTTPException(502 if "bank returned" not in str(e) else 400, f"bank_error: {e}")


@router.post("/demo/reset")
def demo_reset(db: Session = Depends(get_db)):
    """Wipe and reseed the api database, and restore the bank ledger."""
    with runtime.reconcile_lock:
        info = seed.seed_all(db, wipe=True)
        try:
            bank_client.chaos("reset", {})
        except bank_client.BankError as e:
            raise HTTPException(502, f"bank_error: {e}")
        runtime.gap_state.clear()
        runtime.last_reconcile_ts = time.time()  # everything was just reseeded in sync with the bank
        chat.clear_rate_limits()
    bus.emit("DEMO_RESET", f"reseeded {info['users']} users, {info['transactions']} transactions")
    return {"status": "ok", **info}


@router.get("/testcases")
def testcase_list():
    return {"testcases": testcases.TESTCASES}


@router.post("/testcases/{tc_id}/run")
def testcase_run(tc_id: str):
    try:
        return testcases.run(tc_id)
    except KeyError:
        raise HTTPException(404, "unknown_testcase")


@router.get("/metrics")
def metrics(db: Session = Depends(get_db)):
    user_msgs = db.scalars(select(ChatMessage).where(ChatMessage.role == "user")).all()
    by_source = {"default": 0, "free_text": 0}
    blocked: dict[str, int] = {}
    for m in user_msgs:
        by_source[m.meta.get("source", "free_text")] = by_source.get(m.meta.get("source", "free_text"), 0) + 1
        v = m.meta.get("verdict")
        if v and v != "allowed":
            blocked[v] = blocked.get(v, 0) + 1
    rows = db.execute(select(LlmCall.kind, func.count(), func.coalesce(func.sum(LlmCall.tokens_in), 0),
                             func.coalesce(func.sum(LlmCall.tokens_out), 0), func.coalesce(func.sum(LlmCall.cost_usd), 0))
                      .where(LlmCall.ok.is_(True)).group_by(LlmCall.kind)).all()
    by_kind = {k: {"calls": n, "tokens_in": int(ti), "tokens_out": int(to), "cost_usd": float(c)} for k, n, ti, to, c in rows}
    chat_k = by_kind.get("chat", {"calls": 0, "cost_usd": 0.0})
    avg_chat = chat_k["cost_usd"] / chat_k["calls"] if chat_k["calls"] else 0.0
    n_blocked = sum(blocked.values())
    return {
        "chat": {"questions_total": len(user_msgs), "from_default_questions": by_source["default"],
                 "from_free_text": by_source["free_text"], "blocked_by_guard": n_blocked, "blocked_by_verdict": blocked},
        "llm": {"by_kind": by_kind, "total_cost_usd": round(sum(v["cost_usd"] for v in by_kind.values()), 6),
                "total_calls": sum(v["calls"] for v in by_kind.values())},
        "guard_savings": {"gemini_calls_avoided": n_blocked, "estimated_cost_avoided_usd": round(n_blocked * avg_chat, 6)},
        "insights_generated": db.scalar(select(func.count()).select_from(Insight)) or 0,
    }


# ----------------------------------------------------------------------------------------- AI
@router.post("/insights/generate", dependencies=[Depends(require_feature("insights"))])
def insights_generate(req: InsightReq, db: Session = Depends(get_db)):
    user_or_404(db, req.user_id)
    return insights.generate(db, req.user_id, req.window_days, req.as_of)


@router.get("/insights", dependencies=[Depends(require_feature("insights"))])
def insights_list(user_id: str, limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    user_or_404(db, user_id)
    rows = db.scalars(select(Insight).where(Insight.user_id == user_id).order_by(Insight.id.desc()).limit(limit)).all()
    return {"insights": [insights.insight_to_dict(i) for i in rows]}


@router.get("/insights/pocket", dependencies=[Depends(require_feature("insights"))])
def insights_pocket(user_id: str, db: Session = Depends(get_db)):
    """Original Pocket insights vs. the verified ledger for the same window (the before/after story)."""
    user_or_404(db, user_id)
    return {"user_id": user_id, "insights": insights.pocket_comparison(db, user_id)}


@router.get("/chat/suggestions", dependencies=[Depends(require_feature("chat"))])
def chat_suggestions(user_id: str, db: Session = Depends(get_db)):
    user_or_404(db, user_id)
    return suggestions.build(db, user_id)


@router.get("/chat/history", dependencies=[Depends(require_feature("chat"))])
def chat_history(user_id: str, limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db)):
    user_or_404(db, user_id)
    return {"user_id": user_id, "messages": chat.history_to_list(db, user_id, limit)}


@router.delete("/chat/history", dependencies=[Depends(require_feature("chat"))])
def chat_history_clear(user_id: str, db: Session = Depends(get_db)):
    user_or_404(db, user_id)
    n = db.query(ChatMessage).filter(ChatMessage.user_id == user_id).delete()
    db.commit()
    return {"deleted": n}


@router.post("/chat", dependencies=[Depends(require_feature("chat"))])
def chat_ask(req: ChatReq, db: Session = Depends(get_db)):
    user_or_404(db, req.user_id)
    ok, retry = chat.check_rate_limit(req.user_id)
    if not ok:
        bus.emit("RATE_LIMITED", f"chat limit {settings.chat_rate_limit_per_min}/min reached; retry in {retry}s", req.user_id, level="warn")
        return JSONResponse(status_code=429, content={"detail": "rate_limited", "retry_after_s": retry},
                            headers={"Retry-After": str(retry)})
    return chat.ask(db, user_id=req.user_id, message=req.message, source=req.source,
                    suggestion_id=req.suggestion_id, params=req.params)
