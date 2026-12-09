"""Signed webhook delivery from the bank to the Pocket api."""
import hashlib
import hmac
import json
import time
from datetime import datetime, timezone

import httpx

from . import config
from .ledger import BankTxn


def sign(secret: str, timestamp: str, body: bytes) -> str:
    """HMAC-SHA256 over `<timestamp>.<raw body>` (hex digest)."""
    return hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def payload_for(txn: BankTxn) -> dict:
    return {
        "event": "transaction.created",
        "bank_txn_id": txn.bank_txn_id,
        "user_id": txn.user_id,
        "amount_usd": txn.amount_usd,
        "merchant": txn.merchant,
        "category": txn.category,
        "event_date": txn.event_date,
        "booked_at": datetime.now(timezone.utc).isoformat(),
    }


def deliver(txn: BankTxn, *, valid_signature: bool = True) -> dict:
    """POST the transaction to the api. Never raises; returns a description of what happened."""
    body = json.dumps(payload_for(txn), separators=(",", ":")).encode()
    ts = str(int(time.time()))
    secret = config.WEBHOOK_SECRET if valid_signature else "wrong-secret"
    headers = {
        "Content-Type": "application/json",
        "X-Bank-Timestamp": ts,
        "X-Bank-Signature": sign(secret, ts, body),
    }
    try:
        r = httpx.post(config.API_WEBHOOK_URL, content=body, headers=headers, timeout=config.WEBHOOK_TIMEOUT_S)
        try:
            resp = r.json()
        except ValueError:
            resp = {"raw": r.text[:200]}
        return {"sent": True, "status_code": r.status_code, "response": resp}
    except httpx.HTTPError as exc:
        return {"sent": False, "status_code": None, "response": {"error": str(exc)}}
