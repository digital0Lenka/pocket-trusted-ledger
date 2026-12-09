"""POST /webhooks/bank: signed webhook from the bank."""
import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError

from .config import settings
from .events import bus
from .ingest import BankWebhook, store_bank_txn
from .signing import verify_signature

router = APIRouter()


def _handle(body: bytes, timestamp: str | None, signature: str | None) -> dict:
    uid = None
    try:
        peek = json.loads(body)
        uid = peek.get("user_id")
        summary = f"{peek.get('bank_txn_id')} ${float(peek.get('amount_usd', 0)):.2f} {peek.get('merchant')}"
    except (ValueError, TypeError, AttributeError):
        summary = "unparseable body"
    bus.emit("WEBHOOK_RECEIVED", summary, uid)

    ok, reason = verify_signature(settings.bank_webhook_secret, timestamp, signature, body, settings.webhook_tolerance_seconds)
    if not ok:
        bus.emit("SIGNATURE_INVALID", f"rejected: {reason}", uid, {"reason": reason}, "error")
        raise HTTPException(401, reason)
    bus.emit("SIGNATURE_OK", "HMAC verified, timestamp inside replay window", uid)
    try:
        payload = BankWebhook.model_validate_json(body)
    except ValidationError as exc:
        bus.emit("SIGNATURE_INVALID", f"invalid payload: {exc.error_count()} error(s)", uid, level="error")
        raise HTTPException(422, "invalid_payload")
    return store_bank_txn(payload, origin="webhook")


@router.post("/webhooks/bank")
async def bank_webhook(request: Request):
    body = await request.body()
    return await run_in_threadpool(_handle, body, request.headers.get("X-Bank-Timestamp"), request.headers.get("X-Bank-Signature"))
