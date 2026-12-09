"""Transaction queries and user actions (manual entry, category correction, duplicate decisions)."""
from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .categorize import learn_rule, resolve_category
from .config import CATEGORIES
from .events import bus
from .models import Rule, Transaction, User


class TxnError(Exception):
    def __init__(self, status: int, detail: str):
        self.status, self.detail = status, detail


def txn_to_dict(t: Transaction) -> dict:
    tags = [t.source]
    if t.recovered:
        tags.append("recovered")
    if t.status == "suspected_duplicate":
        tags.append("suspected_duplicate")
    if t.status == "duplicate_confirmed":
        tags.append("duplicate_confirmed")
    if t.original_category and t.original_category != t.category:
        tags.append("recategorized")
    return {
        "id": t.id, "user_id": t.user_id, "bank_txn_id": t.bank_txn_id, "event_date": t.event_date.isoformat(),
        "amount_usd": float(t.amount), "merchant": t.merchant, "category": t.category,
        "category_source": t.category_source, "original_category": t.original_category, "status": t.status,
        "source": t.source, "recovered": t.recovered, "gap_days": t.gap_days, "recovered_lag_s": t.recovered_lag_s,
        "duplicate_of": t.duplicate_of, "webhook_hits": t.webhook_hits, "note": t.note, "tags": tags,
        "created_at": t.created_at.isoformat(),
    }


def rule_to_dict(r: Rule) -> dict:
    return {"id": r.id, "user_id": r.user_id, "merchant": r.merchant, "category": r.category, "origin": r.origin,
            "learned_from_txn": r.learned_from_txn, "hits": r.hits, "created_at": r.created_at.isoformat(),
            "description": f"{r.merchant} -> {r.category}, learned from your correction"}


def list_transactions(db: Session, user_id: str, status: str | None = None, category: str | None = None,
                      q: str | None = None, limit: int = 100, offset: int = 0) -> dict:
    conds = [Transaction.user_id == user_id]
    if status:
        conds.append(Transaction.status == status)
    if category:
        conds.append(Transaction.category == category)
    if q:
        conds.append(or_(Transaction.merchant.ilike(f"%{q}%"), Transaction.bank_txn_id.ilike(f"%{q}%")))
    total = db.scalar(select(func.count()).select_from(Transaction).where(*conds)) or 0
    rows = db.scalars(select(Transaction).where(*conds).order_by(Transaction.event_date.desc(), Transaction.id.desc())
                      .limit(limit).offset(offset)).all()
    return {"items": [txn_to_dict(t) for t in rows], "total": total, "limit": limit, "offset": offset}


def create_manual(db: Session, user_id: str, amount, merchant: str, category: str | None, event_date: date | None,
                  note: str | None) -> dict:
    user = db.get(User, user_id)
    if user is None:
        raise TxnError(404, "unknown_user")
    if category is not None and category not in CATEGORIES:
        raise TxnError(422, "invalid_category")
    source = "manual"
    if category is None:
        category, source = resolve_category(db, user_id, merchant, None)
    t = Transaction(user_id=user_id, bank_txn_id=None, event_date=event_date or user.as_of, amount=amount,
                    merchant=merchant, category=category, category_source="manual" if source == "manual" else source,
                    status="active", source="manual", note=note, webhook_hits=0)
    db.add(t)
    db.commit()
    bus.emit("MANUAL_TXN", f"${t.amount} {merchant} -> {category} (added by user)", user_id, {"txn_id": t.id})
    return txn_to_dict(t)


def set_category(db: Session, txn_id: int, category: str) -> dict:
    t = db.get(Transaction, txn_id)
    if t is None:
        raise TxnError(404, "transaction_not_found")
    if category not in CATEGORIES:
        raise TxnError(422, "invalid_category")
    previous = t.category
    t.original_category = t.original_category or previous
    t.category, t.category_source = category, "user"
    rule, is_new, changed = learn_rule(db, t, category)
    db.commit()
    uid = t.user_id
    bus.emit("CATEGORY_CORRECTED", f"{t.merchant} ${t.amount}: {previous} -> {category}", uid, {"txn_id": t.id})
    bus.emit("RULE_LEARNED", f"{t.merchant} -> {category} ({'new rule' if is_new else 'rule updated'})", uid,
             {"rule_id": rule.id, "merchant": t.merchant, "category": category})
    if changed:
        bus.emit("RECATEGORIZED", f"{len(changed)} past {t.merchant} transaction(s) moved to {category}", uid,
                 {"txn_ids": [c.id for c in changed]})
    return {"transaction": txn_to_dict(t), "rule": rule_to_dict(rule), "rule_created": is_new,
            "recategorized": [txn_to_dict(c) for c in changed], "recategorized_count": len(changed)}


def decide_duplicate(db: Session, txn_id: int, decision: str) -> dict:
    t = db.get(Transaction, txn_id)
    if t is None:
        raise TxnError(404, "transaction_not_found")
    if t.status != "suspected_duplicate":
        raise TxnError(409, "not_a_suspected_duplicate")
    if decision == "confirm":
        t.status = "duplicate_confirmed"
    else:
        t.status = "active"
    db.commit()
    if decision == "confirm":
        bus.emit("DUPLICATE_CONFIRMED", f"{t.bank_txn_id} confirmed as duplicate of {t.duplicate_of}; stays excluded", t.user_id, {"txn_id": t.id})
    else:
        bus.emit("DUPLICATE_REJECTED", f"{t.bank_txn_id} is a real purchase; now counted in totals", t.user_id, {"txn_id": t.id})
    return {"transaction": txn_to_dict(t)}
