"""Duplicate detection rules (pure functions).

* exact duplicate: the same bank_txn_id was already stored -> blocked (idempotency)
* fuzzy duplicate: different id, same user + merchant + amount within 48h -> quarantined as suspected_duplicate
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable

FUZZY_WINDOW_DAYS = 2  # 48 hours


@dataclass(frozen=True)
class TxnKey:
    bank_txn_id: str | None
    user_id: str
    merchant: str
    amount: Decimal
    event_date: date


def merchant_key(merchant: str) -> str:
    return " ".join(merchant.lower().split())


def is_exact_duplicate(bank_txn_id: str, known_ids: Iterable[str]) -> bool:
    return bank_txn_id in set(known_ids)


def find_fuzzy_duplicate(candidate: TxnKey, existing: Iterable[TxnKey],
                         window_days: int = FUZZY_WINDOW_DAYS) -> TxnKey | None:
    """Return the existing transaction the candidate probably duplicates, or None."""
    for other in existing:
        if other.bank_txn_id is not None and other.bank_txn_id == candidate.bank_txn_id:
            continue  # same id is an exact duplicate, handled elsewhere
        if other.user_id != candidate.user_id:
            continue
        if merchant_key(other.merchant) != merchant_key(candidate.merchant):
            continue
        if Decimal(other.amount) != Decimal(candidate.amount):
            continue
        if abs((other.event_date - candidate.event_date).days) <= window_days:
            return other
    return None
