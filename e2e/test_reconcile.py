"""Sync gaps and reconciliation."""
from conftest import INTERVAL, wait_until

USER = "U0266"


def test_dropped_webhooks_make_data_partial_then_auto_reconciliation_recovers_them(h, api, auto_reconcile_paused):
    dropped = h.chaos("drop-webhook", user_id=USER, count=2)
    ids = [t["bank_txn_id"] for t in dropped["txns"]]
    assert dropped["webhook_sent"] is False
    assert all(h.ledger_rows(USER, i) == [] for i in ids), "webhooks were dropped, ledger must not have them yet"

    comp = h.completeness(USER)
    assert comp["status"] == "partial" and comp["missing_txns"] == 2
    assert comp["reasons"][0]["code"] == "missing_from_bank"
    assert comp["score"] < 100

    # let the periodic job run again; it must close the gap by itself within a few intervals
    api.post("/api/reconcile/auto", json={"enabled": True})
    wait_until(lambda: h.completeness(USER)["status"] == "complete", timeout=INTERVAL * 4 + 10,
               message="auto-reconciliation should recover the 2 dropped transactions")

    for bank_id in ids:
        rows = h.ledger_rows(USER, bank_id)
        assert len(rows) == 1
        assert rows[0]["recovered"] is True and "recovered" in rows[0]["tags"]

    runs = api.get("/api/reconcile/runs", params={"limit": 20}).json()["runs"]
    assert any(r["recovered"] >= 2 and r["trigger"] == "scheduled" for r in runs), runs[:3]
    types = [e["type"] for e in h.events(USER)]
    assert "GAP_DETECTED" in types and "RECONCILED" in types


def test_manual_reconcile_endpoint_recovers_a_missing_transaction_and_records_a_run(h, api, auto_reconcile_paused):
    dropped = h.chaos("drop-webhook", user_id=USER, merchant="Bolt", amount_usd=13.13, category="Transport")
    bank_id = dropped["txns"][0]["bank_txn_id"]
    assert h.completeness(USER)["missing_txns"] == 1

    r = api.post("/api/reconcile")
    assert r.status_code == 200
    run = r.json()
    assert run["trigger"] == "manual" and run["recovered"] >= 1 and run["missing_found"] >= 1
    assert h.ledger_rows(USER, bank_id)[0]["recovered"] is True
    assert h.completeness(USER)["status"] == "complete"


def test_recovered_totals_include_the_previously_missing_amount(h, api, auto_reconcile_paused):
    before = h.summary(USER)["total_spend_usd"]
    h.chaos("drop-webhook", user_id=USER, merchant="Shell", amount_usd=40.00, category="Transport")
    assert h.summary(USER)["total_spend_usd"] == before, "missing data must not be invented"
    api.post("/api/reconcile")
    assert round(h.summary(USER)["total_spend_usd"] - before, 2) == 40.00


def test_reconcile_status_exposes_interval_and_countdown(api):
    s = api.get("/api/reconcile/status").json()
    assert s["interval_seconds"] == INTERVAL
    assert s["auto_enabled"] is True
    assert s["next_run_at"] and 0 <= s["seconds_until_next"] <= INTERVAL


def test_burst_with_duplicate_stores_each_transaction_once(h):
    res = h.chaos("burst", user_id="U0377", count=4, with_duplicate=True)
    ids = [t["bank_txn_id"] for t in res["txns"]]
    assert len(ids) == 4
    assert all(len(h.ledger_rows("U0377", i)) == 1 for i in ids)
    assert res["delivery_status_codes"].count(200) == 5
