"""Mock bank: the source of truth that the Pocket api reconciles against."""
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Query

from .chaos import router as chaos_router
from .state import ledger

app = FastAPI(title="Mock Bank", version="1.0")
app.include_router(chaos_router)


@app.get("/health")
def health():
    return {"status": "ok", "users": len(ledger.users), "transactions": len(ledger.txns)}


@app.get("/accounts")
def accounts():
    return {"accounts": [{"user_id": u, "txn_count": len(ledger.user_txns(u)), "as_of": ledger.as_of.get(u)}
                         for u in ledger.users]}


@app.get("/accounts/{user_id}/transactions")
def transactions(user_id: str, since: str | None = Query(default=None, description="ISO timestamp; filters on created_at")):
    if not ledger.has_user(user_id):
        raise HTTPException(404, "unknown account")
    since_dt = None
    if since:
        try:
            since_dt = datetime.fromisoformat(since.replace("Z", "+00:00"))
        except ValueError:
            raise HTTPException(422, "since must be an ISO timestamp")
        if since_dt.tzinfo is None:
            since_dt = since_dt.replace(tzinfo=timezone.utc)
    items = ledger.user_txns(user_id, since_dt)
    return {"user_id": user_id, "count": len(items), "transactions": [t.to_dict() for t in items]}


@app.get("/accounts/{user_id}/head")
def head(user_id: str):
    """Cheap sync-health probe: how many transactions does the bank hold for this account?"""
    if not ledger.has_user(user_id):
        raise HTTPException(404, "unknown account")
    items = ledger.user_txns(user_id)
    return {"user_id": user_id, "txn_count": len(items),
            "latest_bank_txn_id": items[-1].bank_txn_id if items else None, "as_of": ledger.as_of.get(user_id)}
