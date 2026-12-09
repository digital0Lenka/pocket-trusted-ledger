"""Webhook ingest: idempotency, fuzzy duplicates, signatures."""
import time

from conftest import sign, webhook_body

USER = "U0047"


def test_exact_duplicate_webhook_leaves_exactly_one_ledger_row_and_logs_duplicate_blocked(h, api):
    sent = h.chaos("send-normal", user_id=USER, merchant="Lidl", amount_usd=17.77, category="Groceries")
    bank_id = sent["txn"]["bank_txn_id"]
    assert sent["delivery"]["response"]["result"] == "stored"

    dup = h.chaos("send-duplicate", user_id=USER, mode="exact", bank_txn_id=bank_id)
    assert dup["delivery"]["response"]["result"] == "duplicate_blocked"

    # a second retry sent straight to the api, signed correctly, is blocked as well
    body = webhook_body(USER, bank_id, amount=17.77, merchant="Lidl", event_date=sent["txn"]["event_date"])
    r = api.post("/webhooks/bank", content=body, headers=sign(body))
    assert r.status_code == 200 and r.json()["result"] == "duplicate_blocked"

    rows = h.ledger_rows(USER, bank_id)
    assert len(rows) == 1
    assert rows[0]["webhook_hits"] == 3
    blocked = [e for e in h.events(USER) if e["type"] == "DUPLICATE_BLOCKED" and bank_id in e["message"]]
    assert len(blocked) >= 2


def test_fuzzy_duplicate_is_quarantined_and_excluded_from_totals(h, api):
    before = h.summary(USER)["total_spend_usd"]
    sent = h.chaos("send-normal", user_id=USER, merchant="Pizza Corner", amount_usd=21.50, category="Dining")
    original_id = sent["txn"]["bank_txn_id"]
    after_original = h.summary(USER)["total_spend_usd"]
    assert round(after_original - before, 2) == 21.50

    fuzzy = h.chaos("send-duplicate", user_id=USER, mode="fuzzy", bank_txn_id=original_id)
    result = fuzzy["delivery"]["response"]
    assert result["result"] == "suspected_duplicate" and result["duplicate_of"] == original_id

    copy = h.ledger_rows(USER, fuzzy["txn"]["bank_txn_id"])[0]
    assert copy["status"] == "suspected_duplicate" and "suspected_duplicate" in copy["tags"]
    summary = h.summary(USER)
    assert summary["total_spend_usd"] == after_original, "quarantined copy must not change totals"
    assert summary["excluded_duplicates"]["count"] >= 1

    comp = h.completeness(USER)
    assert comp["status"] == "partial"
    assert any(r["code"] == "suspected_duplicates" for r in comp["reasons"])

    # the user confirms it is a duplicate: it stays excluded and the data is complete again
    r = api.post(f"/api/transactions/{copy['id']}/duplicate", json={"decision": "confirm"})
    assert r.status_code == 200 and r.json()["transaction"]["status"] == "duplicate_confirmed"
    assert h.summary(USER)["total_spend_usd"] == after_original


def test_rejecting_a_suspected_duplicate_counts_it_in_the_totals(h, api):
    sent = h.chaos("send-normal", user_id=USER, merchant="Bistro Olive", amount_usd=33.30, category="Dining")
    fuzzy = h.chaos("send-duplicate", user_id=USER, mode="fuzzy", bank_txn_id=sent["txn"]["bank_txn_id"])
    copy = h.ledger_rows(USER, fuzzy["txn"]["bank_txn_id"])[0]
    before = h.summary(USER)["total_spend_usd"]
    r = api.post(f"/api/transactions/{copy['id']}/duplicate", json={"decision": "reject"})
    assert r.status_code == 200 and r.json()["transaction"]["status"] == "active"
    assert round(h.summary(USER)["total_spend_usd"] - before, 2) == 33.30


def test_bad_signature_gets_401_and_nothing_is_stored(h, api):
    body = webhook_body(USER, "E_BAD_SIG_1")
    r = api.post("/webhooks/bank", content=body, headers=sign(body, secret="not-the-secret"))
    assert r.status_code == 401 and r.json()["detail"] == "bad_signature"
    assert h.ledger_rows(USER, "E_BAD_SIG_1") == []
    assert any(e["type"] == "SIGNATURE_INVALID" for e in h.events(USER, limit=50))


def test_tampered_body_gets_401(api):
    body = webhook_body(USER, "E_TAMPER_1", amount=5.0)
    headers = sign(body)
    r = api.post("/webhooks/bank", content=webhook_body(USER, "E_TAMPER_1", amount=5000.0), headers=headers)
    assert r.status_code == 401


def test_replayed_webhook_older_than_five_minutes_is_rejected(api):
    body = webhook_body(USER, "E_REPLAY_1")
    old = str(int(time.time()) - 400)
    r = api.post("/webhooks/bank", content=body, headers=sign(body, ts=old))
    assert r.status_code == 401 and r.json()["detail"] == "stale_timestamp"


def test_webhook_without_signature_headers_gets_401(api):
    r = api.post("/webhooks/bank", content=webhook_body(USER, "E_NOHDR_1"), headers={"Content-Type": "application/json"})
    assert r.status_code == 401 and r.json()["detail"] == "missing_headers"


def test_bank_chaos_bad_signature_action_is_rejected_by_the_api(h):
    res = h.chaos("bad-signature", user_id=USER, merchant="Lidl", amount_usd=9.99)
    assert res["delivery"]["status_code"] == 401
    assert h.ledger_rows(USER, res["txn"]["bank_txn_id"]) == []
