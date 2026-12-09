"""Category correction learning and manual transactions."""
USER = "U0377"


def test_category_correction_is_learned_and_applied_to_new_transactions(h, api):
    first = h.chaos("wrong-category", user_id=USER, merchant="Allegro", amount_usd=45.00, category="Groceries")
    second = h.chaos("wrong-category", user_id=USER, merchant="Allegro", amount_usd=19.99, category="Groceries")
    first_row = h.ledger_rows(USER, first["txn"]["bank_txn_id"])[0]
    second_row = h.ledger_rows(USER, second["txn"]["bank_txn_id"])[0]
    assert first_row["category"] == second_row["category"] == "Groceries"
    assert first_row["category_source"] == "bank"

    groceries_before = _category_total(h, "Groceries")
    r = api.patch(f"/api/transactions/{first_row['id']}/category", json={"category": "Shopping"})
    assert r.status_code == 200
    body = r.json()
    assert body["rule_created"] is True
    assert body["rule"]["merchant"] == "Allegro" and body["rule"]["category"] == "Shopping"
    assert [t["id"] for t in body["recategorized"]] == [second_row["id"]], "past Allegro txn must be fixed too"
    assert round(groceries_before - _category_total(h, "Groceries"), 2) == 64.99

    rules = api.get("/api/rules", params={"user_id": USER}).json()["rules"]
    assert any(x["merchant"] == "Allegro" and x["category"] == "Shopping" for x in rules)

    third = h.chaos("wrong-category", user_id=USER, merchant="Allegro", amount_usd=31.00, category="Groceries")
    row = h.ledger_rows(USER, third["txn"]["bank_txn_id"])[0]
    assert row["category"] == "Shopping" and row["category_source"] == "rule"
    types = [e["type"] for e in h.events(USER)]
    assert "RULE_LEARNED" in types and "RECATEGORIZED" in types and "CATEGORIZED" in types


def test_seeded_user_corrections_are_exposed_as_learned_rules(api):
    rules = api.get("/api/rules", params={"user_id": "U0117"}).json()["rules"]
    merchants = {r["merchant"] for r in rules}
    assert {"Amazon", "Zalando", "Uber Eats", "Carrefour", "Cinema City"} <= merchants


def test_manual_transaction_is_added_and_categorized_by_static_rules(api, h):
    before = h.summary("U0002")["total_spend_usd"]
    r = api.post("/api/transactions", json={"user_id": "U0002", "amount_usd": 9.99, "merchant": "Spotify"})
    assert r.status_code == 201
    t = r.json()
    assert t["source"] == "manual" and t["category"] == "Entertainment" and t["bank_txn_id"] is None
    assert round(h.summary("U0002")["total_spend_usd"] - before, 2) == 9.99


def test_invalid_category_is_rejected(api):
    r = api.post("/api/transactions", json={"user_id": "U0002", "amount_usd": 5, "merchant": "X", "category": "Nope"})
    assert r.status_code == 422


def _category_total(h, category: str) -> float:
    cats = h.summary(USER)["by_category"]
    return next((c["amount_usd"] for c in cats if c["category"] == category), 0.0)
