"""Cross-cutting behaviour: SSE stream, event history, CORS, demo reset."""
import json
import threading
import time

import httpx

from conftest import API_URL


def test_events_history_returns_pipeline_events_with_emoji(h):
    h.chaos("send-normal", user_id="U0002", merchant="Tesco", amount_usd=23.45, category="Groceries")
    evs = h.events("U0002", limit=30)
    types = [e["type"] for e in evs]
    assert "WEBHOOK_RECEIVED" in types and "SIGNATURE_OK" in types and "TXN_STORED" in types
    assert all(e["emoji"] and e["ts"] and "id" in e for e in evs)


def test_sse_stream_pushes_pipeline_events_live(h):
    received: list[dict] = []
    ready = threading.Event()

    def listen():
        with httpx.stream("GET", f"{API_URL}/api/events/stream", params={"user_id": "U0002"}, timeout=20) as r:
            assert r.headers["content-type"].startswith("text/event-stream")
            ready.set()
            for line in r.iter_lines():
                if line.startswith("data:"):
                    received.append(json.loads(line[5:]))
                    if any(e["type"] == "TXN_STORED" for e in received):
                        return

    t = threading.Thread(target=listen, daemon=True)
    t.start()
    assert ready.wait(10)
    time.sleep(0.5)
    h.chaos("send-normal", user_id="U0002", merchant="Auchan", amount_usd=14.20, category="Groceries")
    t.join(timeout=15)
    types = [e["type"] for e in received]
    assert "WEBHOOK_RECEIVED" in types and "TXN_STORED" in types, types


def test_cors_allows_only_the_configured_web_origin(api):
    ok = api.options("/api/features", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    bad = api.options("/api/features", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in bad.headers


def test_unknown_user_is_404(api):
    assert api.get("/api/analytics/summary", params={"user_id": "U9999"}).status_code == 404


def test_bank_exposes_transactions_since_a_timestamp(bank):
    all_txns = bank.get("/accounts/U0002/transactions").json()["transactions"]
    future = bank.get("/accounts/U0002/transactions", params={"since": "2999-01-01T00:00:00Z"}).json()
    assert len(all_txns) >= 10 and future["count"] == 0


def test_showcase_users_are_seeded_with_reasons(api):
    users = api.get("/api/users").json()["users"]
    ids = {u["user_id"] for u in users}
    assert {"U0001", "U0002", "U0037", "U0117", "U0377", "U0006", "U0047", "U0266"} == ids
    assert all(u["reason"] and u["label"] for u in users)


def test_demo_reset_restores_the_seeded_state(h, api):
    h.chaos("send-normal", user_id="U0002", merchant="Rewe", amount_usd=44.44, category="Groceries")
    assert api.post("/api/demo/reset").status_code == 200
    seeded = api.get("/api/transactions", params={"user_id": "U0002", "limit": 100}).json()
    assert seeded["total"] == 10
    assert h.completeness("U0002")["status"] == "complete"
