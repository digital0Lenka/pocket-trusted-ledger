"""Shared fixtures and helpers for the end-to-end suite (runs against the real bank + api + ai-stub containers)."""
import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timezone

import httpx
import pytest

API_URL = os.environ.get("API_URL", "http://api-test:8000")
BANK_URL = os.environ.get("BANK_URL", "http://bank-test:8081")
STUB_URL = os.environ.get("STUB_URL", "http://ai-stub:9000")
SECRET = os.environ.get("BANK_WEBHOOK_SECRET", "test-secret")
INTERVAL = int(os.environ.get("RECONCILE_INTERVAL_SECONDS", "5"))


def wait_until(predicate, timeout=30.0, interval=0.5, message="condition not met"):
    """Poll until predicate() returns a truthy value; return it, or fail the test after `timeout` seconds."""
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    pytest.fail(f"timed out after {timeout}s: {message} (last value: {last!r})")


def sign(body: bytes, ts: str | None = None, secret: str = SECRET) -> dict:
    ts = ts or str(int(time.time()))
    sig = hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    return {"X-Bank-Timestamp": ts, "X-Bank-Signature": sig, "Content-Type": "application/json"}


def webhook_body(user_id: str, bank_txn_id: str, amount=10.0, merchant="Lidl", category="Groceries",
                 event_date="2026-09-01") -> bytes:
    return json.dumps({"event": "transaction.created", "bank_txn_id": bank_txn_id, "user_id": user_id,
                       "amount_usd": amount, "merchant": merchant, "category": category, "event_date": event_date,
                       "booked_at": datetime.now(timezone.utc).isoformat()}, separators=(",", ":")).encode()


@pytest.fixture(scope="session")
def api():
    with httpx.Client(base_url=API_URL, timeout=60) as c:
        yield c


@pytest.fixture(scope="session")
def bank():
    with httpx.Client(base_url=BANK_URL, timeout=30) as c:
        yield c


@pytest.fixture(scope="session")
def stub():
    with httpx.Client(base_url=STUB_URL, timeout=30) as c:
        yield c


@pytest.fixture(scope="session", autouse=True)
def stack_ready(api, bank, stub):
    """Wait for every service, then reset the demo data so the suite starts from the seeded state."""
    for name, client in (("bank", bank), ("ai-stub", stub), ("api", api)):
        wait_until(lambda c=client: _healthy(c), timeout=90, message=f"{name} /health")
    r = api.post("/api/demo/reset")
    assert r.status_code == 200, r.text
    stub.post("/stub/reset")


def _healthy(client) -> bool:
    try:
        return client.get("/health").status_code == 200
    except httpx.HTTPError:
        return False


@pytest.fixture
def auto_reconcile_paused(api):
    """Pause the periodic reconciliation so a gap stays visible; resume afterwards."""
    api.post("/api/reconcile/auto", json={"enabled": False})
    yield
    api.post("/api/reconcile/auto", json={"enabled": True})


@pytest.fixture(autouse=True)
def reset_stub(stub):
    stub.post("/stub/reset")


# ------------------------------------------------------------------ small API helpers used by many tests
class Helpers:
    def __init__(self, api, bank, stub):
        self.api, self.bank, self.stub = api, bank, stub

    def chaos(self, action: str, **payload) -> dict:
        r = self.bank.post(f"/chaos/{action}", json=payload)
        assert r.status_code == 200, r.text
        return r.json()

    def ledger_rows(self, user_id: str, bank_txn_id: str) -> list[dict]:
        r = self.api.get("/api/transactions", params={"user_id": user_id, "q": bank_txn_id, "limit": 50})
        assert r.status_code == 200, r.text
        return [t for t in r.json()["items"] if t["bank_txn_id"] == bank_txn_id]

    def summary(self, user_id: str, days: int = 30) -> dict:
        r = self.api.get("/api/analytics/summary", params={"user_id": user_id, "days": days})
        assert r.status_code == 200, r.text
        return r.json()

    def completeness(self, user_id: str) -> dict:
        r = self.api.get("/api/completeness", params={"user_id": user_id})
        assert r.status_code == 200, r.text
        return r.json()

    def events(self, user_id: str | None = None, limit: int = 300) -> list[dict]:
        params = {"limit": limit}
        if user_id:
            params["user_id"] = user_id
        return self.api.get("/api/events", params=params).json()["events"]

    def stub_stats(self) -> dict:
        return self.stub.get("/stats").json()


@pytest.fixture
def h(api, bank, stub) -> Helpers:
    return Helpers(api, bank, stub)
