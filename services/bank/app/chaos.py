"""Chaos panel: endpoints that make the bank misbehave on purpose."""
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import webhook
from .state import ledger

router = APIRouter(prefix="/chaos", tags=["chaos"])


class TxnSpec(BaseModel):
    user_id: str
    merchant: str | None = None
    amount_usd: float | None = Field(default=None, gt=0, le=100000)
    category: str | None = None


class DuplicateReq(BaseModel):
    user_id: str
    mode: Literal["exact", "fuzzy"] = "exact"
    bank_txn_id: str | None = Field(default=None, description="Transaction to duplicate; default = user's latest")


class DropReq(TxnSpec):
    count: int = Field(default=1, ge=1, le=10)


class BurstReq(BaseModel):
    user_id: str
    count: int = Field(default=5, ge=2, le=20)
    with_duplicate: bool = True


class ResetReq(BaseModel):
    user_id: str | None = None


def _check_user(user_id: str) -> None:
    if not ledger.has_user(user_id):
        raise HTTPException(404, f"unknown user {user_id}")


@router.post("/send-normal")
def send_normal(req: TxnSpec):
    """Book a new realistic transaction and webhook it to the api."""
    _check_user(req.user_id)
    txn = ledger.create(req.user_id, req.merchant, req.amount_usd, req.category)
    delivery = webhook.deliver(txn)
    return {"action": "send-normal", "user_id": req.user_id, "txn": txn.to_dict(), "webhook_sent": True,
            "delivery": delivery, "note": "New transaction booked and webhooked."}


@router.post("/send-duplicate")
def send_duplicate(req: DuplicateReq):
    """exact: re-send the same webhook (same bank_txn_id). fuzzy: new id, same amount/merchant/date."""
    _check_user(req.user_id)
    original = ledger.txns.get(req.bank_txn_id) if req.bank_txn_id else ledger.latest(req.user_id)
    if original is None or original.user_id != req.user_id:
        raise HTTPException(404, "transaction to duplicate not found for this user")
    if req.mode == "exact":
        delivery = webhook.deliver(original)
        note = "Exact same bank_txn_id re-sent (retry storm); api must keep exactly one row."
        txn = original
    else:
        txn = ledger.clone_fuzzy(original)
        delivery = webhook.deliver(txn)
        note = f"New id {txn.bank_txn_id} with same amount/merchant/date as {original.bank_txn_id} (fuzzy duplicate)."
    return {"action": "send-duplicate", "mode": req.mode, "user_id": req.user_id, "txn": txn.to_dict(),
            "original_bank_txn_id": original.bank_txn_id, "webhook_sent": True, "delivery": delivery, "note": note}


@router.post("/drop-webhook")
def drop_webhook(req: DropReq):
    """Book transaction(s) at the bank but never webhook them: creates a sync gap."""
    _check_user(req.user_id)
    txns = [ledger.create(req.user_id, req.merchant, req.amount_usd, req.category) for _ in range(req.count)]
    return {"action": "drop-webhook", "user_id": req.user_id, "txns": [t.to_dict() for t in txns],
            "webhook_sent": False, "note": f"{len(txns)} transaction(s) exist at the bank but were NOT webhooked (sync gap)."}


@router.post("/wrong-category")
def wrong_category(req: TxnSpec):
    """Send a transaction whose bank-side category is wrong (e.g. Allegro as Groceries)."""
    _check_user(req.user_id)
    txn = ledger.create_wrong_category(req.user_id, req.merchant, req.amount_usd, req.category)
    delivery = webhook.deliver(txn)
    return {"action": "wrong-category", "user_id": req.user_id, "txn": txn.to_dict(),
            "correct_category": "Shopping", "webhook_sent": True, "delivery": delivery,
            "note": f"{txn.merchant} sent as {txn.category} (should be Shopping)."}


@router.post("/burst")
def burst(req: BurstReq):
    """Send N normal transactions back to back, plus one exact duplicate of the first."""
    _check_user(req.user_id)
    sent, deliveries = [], []
    for _ in range(req.count):
        t = ledger.create(req.user_id)
        sent.append(t.to_dict())
        deliveries.append(webhook.deliver(t)["status_code"])
    if req.with_duplicate:
        first = ledger.txns[sent[0]["bank_txn_id"]]
        deliveries.append(webhook.deliver(first)["status_code"])
    return {"action": "burst", "user_id": req.user_id, "txns": sent, "webhook_sent": True,
            "delivery_status_codes": deliveries,
            "note": f"{req.count} transactions sent" + (" + 1 exact duplicate." if req.with_duplicate else ".")}


@router.post("/bad-signature")
def bad_signature(req: TxnSpec):
    """Send a forged webhook (wrong HMAC). The api must reject it with 401 and store nothing."""
    _check_user(req.user_id)
    txn = ledger.create(req.user_id, req.merchant, req.amount_usd, req.category)
    delivery = webhook.deliver(txn, valid_signature=False)
    return {"action": "bad-signature", "user_id": req.user_id, "txn": txn.to_dict(), "webhook_sent": True,
            "delivery": delivery,
            "note": "Webhook signed with the wrong secret. The txn exists at the bank, so reconciliation will later recover it."}


@router.post("/reset")
def reset(req: ResetReq | None = None):
    """Restore the seeded ledger (all users, or one user)."""
    user_id = req.user_id if req else None
    if user_id:
        _check_user(user_id)
    ledger.seed(user_id)
    return {"action": "reset", "user_id": user_id, "note": "Bank ledger restored from CSV seed."}
