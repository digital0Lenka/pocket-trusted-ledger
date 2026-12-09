"""Ingest: turn a bank transaction (from a webhook or from reconciliation) into a ledger row.

Idempotency: bank_txn_id is UNIQUE, so the same transaction can never be stored twice.
Fuzzy duplicates (same user + merchant + amount within 48h, new id) are quarantined as suspected_duplicate.
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .categorize import resolve_category
from .db import SessionLocal
from .dedup import TxnKey, find_fuzzy_duplicate
from .events import bus
from .models import Transaction, User


class BankWebhook(BaseModel):
    event: str = "transaction.created"
    bank_txn_id: str = Field(min_length=1, max_length=32)
    user_id: str = Field(min_length=1, max_length=16)
    amount_usd: Decimal = Field(gt=0)
    merchant: str = Field(min_length=1, max_length=80)
    category: str | None = None
    event_date: date
    booked_at: datetime | None = None


def _blocked(db, payload: BankWebhook) -> dict:
    existing = db.scalar(select(Transaction).where(Transaction.bank_txn_id == payload.bank_txn_id))
    hits = 1
    if existing is not None:
        existing.webhook_hits += 1
        hits = existing.webhook_hits
        db.commit()
    bus.emit("DUPLICATE_BLOCKED", f"{payload.bank_txn_id} already in ledger (seen {hits}x); nothing stored",
             payload.user_id, {"bank_txn_id": payload.bank_txn_id, "hits": hits})
    return {"result": "duplicate_blocked", "bank_txn_id": payload.bank_txn_id, "txn_id": existing.id if existing else None}


def store_bank_txn(payload: BankWebhook, origin: str = "webhook", lag_s: int | None = None) -> dict:
    """Store one bank transaction. origin is 'webhook' or 'reconcile'. Returns a small result dict."""
    amount = Decimal(payload.amount_usd).quantize(Decimal("0.01"))
    with SessionLocal() as db:
        if db.get(User, payload.user_id) is None:
            bus.emit("TXN_STORED", f"{payload.bank_txn_id} ignored: unknown user", payload.user_id, level="warn")
            return {"result": "ignored_unknown_user"}
        if db.scalar(select(Transaction.id).where(Transaction.bank_txn_id == payload.bank_txn_id)) is not None:
            return _blocked(db, payload)

        near = db.scalars(select(Transaction).where(
            Transaction.user_id == payload.user_id, Transaction.status == "active",
            Transaction.event_date.between(payload.event_date - timedelta(days=2), payload.event_date + timedelta(days=2)),
        )).all()
        candidate = TxnKey(payload.bank_txn_id, payload.user_id, payload.merchant, amount, payload.event_date)
        match = find_fuzzy_duplicate(
            candidate, [TxnKey(t.bank_txn_id, t.user_id, t.merchant, t.amount, t.event_date) for t in near])

        category, source = resolve_category(db, payload.user_id, payload.merchant, payload.category)
        txn = Transaction(
            user_id=payload.user_id, bank_txn_id=payload.bank_txn_id, event_date=payload.event_date, amount=amount,
            merchant=payload.merchant, category=category, category_source=source,
            status="suspected_duplicate" if match else "active", source="bank",
            recovered=origin == "reconcile", recovered_lag_s=lag_s if origin == "reconcile" else None,
            duplicate_of=match.bank_txn_id if match else None, webhook_hits=1 if origin == "webhook" else 0,
            created_at=datetime.now(timezone.utc),
        )
        db.add(txn)
        try:
            db.commit()
        except IntegrityError:  # a concurrent identical webhook won the race
            db.rollback()
            return _blocked(db, payload)

        uid = payload.user_id
        tag = " (recovered)" if origin == "reconcile" else ""
        bus.emit("TXN_STORED", f"{payload.bank_txn_id} ${amount} {payload.merchant} -> {category}{tag}", uid,
                 {"txn_id": txn.id, "bank_txn_id": payload.bank_txn_id, "category": category, "category_source": source})
        if source in ("rule", "gemini"):
            how = "learned rule" if source == "rule" else "Gemini"
            bus.emit("CATEGORIZED", f"{payload.merchant} -> {category} via {how}"
                     + (f" (bank said {payload.category})" if payload.category and payload.category != category else ""), uid,
                     {"txn_id": txn.id, "source": source})
        if match:
            bus.emit("SUSPECTED_DUPLICATE",
                     f"{payload.bank_txn_id} looks like {match.bank_txn_id} (same amount/merchant/date); quarantined, excluded from totals",
                     uid, {"txn_id": txn.id, "duplicate_of": match.bank_txn_id}, "warn")
        return {"result": "suspected_duplicate" if match else "stored", "txn_id": txn.id,
                "bank_txn_id": payload.bank_txn_id, "category": category, "category_source": source,
                "duplicate_of": match.bank_txn_id if match else None}
