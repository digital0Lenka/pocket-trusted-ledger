"""Webhook signature verification (pure, no I/O)."""
import hashlib
import hmac
import time


def compute_signature(secret: str, timestamp: str, body: bytes) -> str:
    """HMAC-SHA256 hex digest over `<timestamp>.<raw body>`."""
    return hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def verify_signature(secret: str, timestamp: str | None, signature: str | None, body: bytes,
                     tolerance_s: int = 300, now: float | None = None) -> tuple[bool, str]:
    """Return (ok, reason). reason is one of ok | missing_headers | bad_timestamp | stale_timestamp | bad_signature."""
    if not timestamp or not signature:
        return False, "missing_headers"
    try:
        ts = int(timestamp)
    except ValueError:
        return False, "bad_timestamp"
    now = time.time() if now is None else now
    if abs(now - ts) > tolerance_s:
        return False, "stale_timestamp"
    expected = compute_signature(secret, timestamp, body)
    if not hmac.compare_digest(expected, signature.strip().lower()):
        return False, "bad_signature"
    return True, "ok"
