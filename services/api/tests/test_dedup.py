from datetime import date
from decimal import Decimal

from app.dedup import TxnKey, find_fuzzy_duplicate, is_exact_duplicate, merchant_key


def key(bank_id, merchant="Lidl", amount="12.40", day=10, user="U1"):
    return TxnKey(bank_id, user, merchant, Decimal(amount), date(2026, 9, day))


def test_exact_duplicate_is_detected_by_bank_txn_id():
    assert is_exact_duplicate("E1", ["E0", "E1"])
    assert not is_exact_duplicate("E2", ["E0", "E1"])


def test_fuzzy_duplicate_same_merchant_amount_and_day_is_flagged():
    existing = [key("E1")]
    assert find_fuzzy_duplicate(key("E2"), existing) is existing[0]


def test_fuzzy_duplicate_within_48_hours_is_flagged():
    assert find_fuzzy_duplicate(key("E2", day=12), [key("E1", day=10)]) is not None


def test_fuzzy_duplicate_three_days_apart_is_not_flagged():
    assert find_fuzzy_duplicate(key("E2", day=13), [key("E1", day=10)]) is None


def test_different_amount_is_not_a_duplicate():
    assert find_fuzzy_duplicate(key("E2", amount="12.41"), [key("E1")]) is None


def test_different_user_is_not_a_duplicate():
    assert find_fuzzy_duplicate(key("E2", user="U2"), [key("E1")]) is None


def test_merchant_match_ignores_case_and_spacing():
    assert merchant_key("  Uber   Eats ") == merchant_key("uber eats")
    assert find_fuzzy_duplicate(key("E2", merchant="UBER EATS"), [key("E1", merchant="Uber Eats")]) is not None


def test_same_bank_id_is_not_treated_as_a_fuzzy_duplicate_of_itself():
    assert find_fuzzy_duplicate(key("E1"), [key("E1")]) is None
