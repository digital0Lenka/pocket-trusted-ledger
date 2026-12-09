"""Thin HTTP client for the mock bank."""
import httpx

from .config import settings

CHAOS_ACTIONS = {"send-normal", "send-duplicate", "drop-webhook", "wrong-category", "burst", "bad-signature", "reset"}


class BankError(Exception):
    pass


def list_transactions(user_id: str, since: str | None = None) -> list[dict]:
    try:
        r = httpx.get(f"{settings.bank_url}/accounts/{user_id}/transactions",
                      params={"since": since} if since else None, timeout=10)
        r.raise_for_status()
        return r.json()["transactions"]
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise BankError(str(exc)) from exc


def chaos(action: str, payload: dict | None = None) -> dict:
    if action not in CHAOS_ACTIONS:
        raise BankError(f"unknown chaos action {action}")
    try:
        r = httpx.post(f"{settings.bank_url}/chaos/{action}", json=payload or {}, timeout=15)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPStatusError as exc:
        raise BankError(f"bank returned {exc.response.status_code}: {exc.response.text[:200]}") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise BankError(str(exc)) from exc
