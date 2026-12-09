from app.completeness import evaluate


def ev(**kw):
    base = dict(bank_count=10, ledger_bank_count=10, suspected_duplicates=0, seconds_since_reconcile=5, stale_after_s=180)
    base.update(kw)
    return evaluate(**base)


def test_complete_when_ledger_matches_bank():
    r = ev()
    assert r["status"] == "complete" and r["score"] == 100 and r["reasons"] == []


def test_partial_when_bank_has_transactions_we_did_not_receive():
    r = ev(bank_count=12)
    assert r["status"] == "partial"
    assert r["missing_txns"] == 2
    assert r["reasons"][0]["code"] == "missing_from_bank"
    assert r["score"] == 60


def test_partial_when_duplicates_await_review():
    r = ev(suspected_duplicates=1)
    assert r["status"] == "partial" and r["suspected_duplicates"] == 1
    assert r["score"] == 90


def test_stale_when_last_reconcile_is_too_old():
    r = ev(seconds_since_reconcile=500)
    assert r["status"] == "stale"
    assert r["reasons"][0]["code"] == "stale_reconcile"


def test_stale_when_bank_unreachable():
    r = ev(bank_count=None)
    assert r["status"] == "stale"
    assert any(x["code"] == "bank_unreachable" for x in r["reasons"])
    assert r["score"] <= 50


def test_partial_takes_precedence_over_stale():
    assert ev(bank_count=11, seconds_since_reconcile=999)["status"] == "partial"


def test_score_penalties_are_capped_and_never_negative():
    r = ev(bank_count=100, suspected_duplicates=50)
    assert r["score"] == 100 - 60 - 30
