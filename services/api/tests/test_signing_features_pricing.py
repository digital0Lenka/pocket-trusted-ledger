import time

from app.features import compute_features
from app.pricing import cost_usd, price_for
from app.signing import compute_signature, verify_signature

SECRET = "s3cret"
BODY = b'{"bank_txn_id":"E1"}'


def signed(ts):
    return str(ts), compute_signature(SECRET, str(ts), BODY)


def test_valid_signature_is_accepted():
    ts, sig = signed(int(time.time()))
    assert verify_signature(SECRET, ts, sig, BODY) == (True, "ok")


def test_wrong_secret_or_tampered_body_is_rejected():
    ts, sig = signed(int(time.time()))
    assert verify_signature("other", ts, sig, BODY) == (False, "bad_signature")
    assert verify_signature(SECRET, ts, sig, BODY + b" ") == (False, "bad_signature")


def test_old_timestamp_is_rejected_as_replay():
    ts, sig = signed(int(time.time()) - 301)
    assert verify_signature(SECRET, ts, sig, BODY) == (False, "stale_timestamp")


def test_missing_headers_are_rejected():
    assert verify_signature(SECRET, None, None, BODY) == (False, "missing_headers")


def test_features_all_enabled_when_gemini_and_jev_are_configured():
    f = compute_features("key", "gemini-2.5-flash", "http://jev/v1", "k", "m")
    assert f["insights"] and f["chat"] and f["reasons"] == {}


def test_without_gemini_key_both_ai_features_are_off():
    f = compute_features("", "gemini-2.5-flash", "http://jev/v1", "k", "m")
    assert not f["insights"] and not f["chat"]
    assert "GEMINI_API_KEY" in f["reasons"]["insights"]


def test_without_jev_chat_still_works_with_gemini_as_the_guard():
    f = compute_features("key", "gemini-2.5-flash", "", "", "")
    assert f["insights"] and f["chat"] and f["guard"] == "gemini" and f["reasons"] == {}


def test_with_jev_configured_jev_is_the_guard():
    assert compute_features("key", "m", "http://jev/v1", "k", "m")["guard"] == "jev"


def test_case_prices():
    assert price_for("gemini-2.5-flash") == (0.35, 1.50)
    assert price_for("gemini-2.5-pro") == (3.00, 15.00)
    assert cost_usd("gemini-2.5-flash", 1_000_000, 1_000_000) == 1.85
    assert cost_usd("gemini-2.5-flash", 812, 164) == round((812 * 0.35 + 164 * 1.5) / 1e6, 6)
