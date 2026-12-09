"""Data completeness score for a user's ledger.

The pure `evaluate` function is unit-tested; `check` gathers the inputs (bank head probe + ledger counts).
"""
import time

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings


def evaluate(*, bank_count: int | None, ledger_bank_count: int, suspected_duplicates: int,
             seconds_since_reconcile: float | None, stale_after_s: float) -> dict:
    """Return {status: complete|partial|stale, score, reasons[], missing_txns, suspected_duplicates}."""
    reasons: list[dict] = []
    missing = 0
    if bank_count is None:
        reasons.append({"code": "bank_unreachable", "message": "The bank could not be reached, so completeness cannot be verified."})
    else:
        missing = max(0, bank_count - ledger_bank_count)
        if missing:
            reasons.append({"code": "missing_from_bank",
                            "message": f"{missing} bank transaction{'s' if missing != 1 else ''} not received yet (sync gap). Reconciling will recover them."})
    if suspected_duplicates:
        reasons.append({"code": "suspected_duplicates",
                        "message": f"{suspected_duplicates} suspected duplicate{'s' if suspected_duplicates != 1 else ''} excluded from totals until you review."})
    stale = seconds_since_reconcile is not None and seconds_since_reconcile > stale_after_s
    if stale:
        reasons.append({"code": "stale_reconcile",
                        "message": f"The last successful reconciliation was {int(seconds_since_reconcile)}s ago."})

    if missing or suspected_duplicates:
        status = "partial"
    elif bank_count is None or stale:
        status = "stale"
    else:
        status = "complete"

    score = 100 - 20 * min(missing, 3) - 10 * min(suspected_duplicates, 3)
    if status == "stale":
        score = min(score, 50)
    return {"status": status, "score": max(0, score), "reasons": reasons,
            "missing_txns": missing, "suspected_duplicates": suspected_duplicates}


def stale_threshold_s() -> float:
    return max(3 * settings.reconcile_interval_seconds, 180)


def check(db: Session, user_id: str) -> dict:
    """Probe the bank (cheap head call) and combine with ledger counts."""
    from . import runtime
    from .models import Transaction  # local import keeps `evaluate` importable without a DB

    bank_count = None
    try:
        r = httpx.get(f"{settings.bank_url}/accounts/{user_id}/head", timeout=3)
        r.raise_for_status()
        bank_count = int(r.json()["txn_count"])
    except (httpx.HTTPError, KeyError, ValueError):
        pass
    ledger_bank_count = db.scalar(select(func.count()).select_from(Transaction).where(
        Transaction.user_id == user_id, Transaction.bank_txn_id.is_not(None))) or 0
    suspected = db.scalar(select(func.count()).select_from(Transaction).where(
        Transaction.user_id == user_id, Transaction.status == "suspected_duplicate")) or 0
    reference = max(runtime.last_reconcile_ts or 0, runtime.started_ts)
    result = evaluate(bank_count=bank_count, ledger_bank_count=ledger_bank_count, suspected_duplicates=suspected,
                      seconds_since_reconcile=time.time() - reference, stale_after_s=stale_threshold_s())
    result["user_id"] = user_id
    result["bank_txn_count"] = bank_count
    result["ledger_txn_count"] = ledger_bank_count
    return result
