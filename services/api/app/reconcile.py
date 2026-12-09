"""Reconciliation: diff the bank's ledger against ours and recover whatever webhooks missed."""
import time
from datetime import date, datetime, timezone

from sqlalchemy import select

from . import bank_client, runtime
from .db import SessionLocal
from .events import bus
from .ingest import BankWebhook, store_bank_txn
from .models import ReconciliationRun, Transaction, User


def announce_gap(user_id: str, missing: int, ids: list[str] | None = None) -> bool:
    """Emit GAP_DETECTED once per distinct gap size. Returns True when it was newly announced."""
    if missing <= 0:
        runtime.gap_state.pop(user_id, None)
        return False
    if runtime.gap_state.get(user_id) == missing:
        return False
    runtime.gap_state[user_id] = missing
    detail = f" ({', '.join(ids[:5])})" if ids else ""
    bus.emit("GAP_DETECTED", f"{missing} bank transaction(s) missing from ledger{detail}", user_id,
             {"missing": missing, "bank_txn_ids": ids or []}, "warn")
    return True


def run_reconcile(trigger: str = "scheduled", wait: bool = False) -> dict:
    """Reconcile all showcase users. One run at a time; returns the stored run as a dict."""
    if not runtime.reconcile_lock.acquire(timeout=15 if wait else 0.01):
        return {"status": "busy", "detail": "another reconciliation is running"}
    started = time.perf_counter()
    started_at = datetime.now(timezone.utc)
    totals = {"users": 0, "missing": 0, "recovered": 0, "suspected": 0, "extra": 0}
    per_user: list[dict] = []
    status = "ok"
    try:
        with SessionLocal() as db:
            user_ids = [u for (u,) in db.execute(select(User.user_id).order_by(User.user_id)).all()]
        if trigger != "scheduled":
            bus.emit("RECONCILE_STARTED", f"{trigger} reconciliation of {len(user_ids)} accounts")
        for uid in user_ids:
            try:
                info = _reconcile_user(uid)
            except bank_client.BankError as exc:
                status = "error"
                bus.emit("RECONCILE_ERROR", f"{uid}: {exc}", uid, level="error")
                continue
            totals["users"] += 1
            totals["missing"] += info["missing"]
            totals["recovered"] += info["recovered"]
            totals["suspected"] += info["suspected"]
            totals["extra"] += info["extra"]
            if info["missing"] or info["extra"]:
                per_user.append(info)
        if status == "ok":
            runtime.last_reconcile_ts = time.time()
        duration = int((time.perf_counter() - started) * 1000)
        with SessionLocal() as db:
            run = ReconciliationRun(
                trigger=trigger, started_at=started_at, finished_at=datetime.now(timezone.utc), duration_ms=duration,
                users_checked=totals["users"], missing_found=totals["missing"], recovered=totals["recovered"],
                suspected_duplicates=totals["suspected"], extra_in_ledger=totals["extra"], status=status,
                details={"users": per_user})
            db.add(run)
            db.commit()
            result = run_to_dict(run)
        if totals["missing"] == 0:
            bus.emit("RECONCILE_OK", f"ledger matches bank for {totals['users']} accounts ({duration}ms)", None,
                     {"run_id": result["id"]}, "debug")
        return result
    finally:
        runtime.reconcile_lock.release()


def _reconcile_user(user_id: str) -> dict:
    bank_txns = bank_client.list_transactions(user_id)
    with SessionLocal() as db:
        ledger_ids = set(db.scalars(select(Transaction.bank_txn_id).where(
            Transaction.user_id == user_id, Transaction.bank_txn_id.is_not(None))).all())
    bank_ids = {t["bank_txn_id"] for t in bank_txns}
    missing = [t for t in bank_txns if t["bank_txn_id"] not in ledger_ids]
    extra = ledger_ids - bank_ids
    if missing:
        announce_gap(user_id, len(missing), [t["bank_txn_id"] for t in missing])
    if extra:
        bus.emit("LEDGER_EXTRA", f"{len(extra)} ledger transaction(s) not found at the bank: {', '.join(sorted(extra)[:5])}",
                 user_id, {"bank_txn_ids": sorted(extra)}, "warn")
    recovered = suspected = 0
    for t in missing:
        created = datetime.fromisoformat(t["created_at"])
        lag = max(0, int((datetime.now(timezone.utc) - created).total_seconds()))
        res = store_bank_txn(BankWebhook(
            bank_txn_id=t["bank_txn_id"], user_id=user_id, amount_usd=t["amount_usd"], merchant=t["merchant"],
            category=t["category"], event_date=date.fromisoformat(t["event_date"])), origin="reconcile", lag_s=lag)
        if res["result"] == "stored":
            recovered += 1
        elif res["result"] == "suspected_duplicate":
            suspected += 1
    if missing:
        runtime.gap_state.pop(user_id, None)
        bus.emit("RECONCILED", f"+{recovered} recovered, {suspected} quarantined", user_id,
                 {"recovered": recovered, "suspected": suspected, "missing": len(missing)})
    return {"user_id": user_id, "missing": len(missing), "recovered": recovered, "suspected": suspected,
            "extra": len(extra)}


def run_to_dict(r: ReconciliationRun) -> dict:
    return {"id": r.id, "trigger": r.trigger, "started_at": r.started_at.isoformat(),
            "finished_at": r.finished_at.isoformat() if r.finished_at else None, "duration_ms": r.duration_ms,
            "users_checked": r.users_checked, "missing_found": r.missing_found, "recovered": r.recovered,
            "suspected_duplicates": r.suspected_duplicates, "extra_in_ledger": r.extra_in_ledger,
            "status": r.status, "details": r.details}
