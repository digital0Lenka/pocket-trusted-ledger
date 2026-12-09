"""In-memory "truth" ledger of the mock bank, seeded from the Pocket CSV export."""
import csv
import json
import os
import random
import threading
from dataclasses import dataclass, asdict
from datetime import datetime, timezone

# Realistic merchant pool for generated transactions: category -> [(merchant, min, max)]
POOL = {
    "Groceries": [("Lidl", 8, 60), ("Biedronka", 6, 45), ("Rewe", 10, 70), ("Tesco", 12, 80),
                  ("Auchan", 10, 70), ("Carrefour", 8, 60)],
    "Transport": [("Uber", 6, 30), ("Bolt", 5, 25), ("Shell", 20, 60), ("Orlen", 20, 60),
                  ("Metro ticket", 3, 15)],
    "Dining": [("Cafe Luna", 4, 25), ("Pizza Corner", 8, 35), ("Bistro Olive", 10, 45),
               ("Starbucks", 4, 15), ("Uber Eats", 9, 40)],
    "Entertainment": [("Cinema City", 8, 20), ("Steam", 5, 40), ("Netflix", 8, 16)],
}
# Ambiguous marketplaces whose category the bank often gets wrong.
WRONG_CATEGORY_POOL = [("Allegro", "Groceries"), ("Zalando", "Bills"), ("Amazon", "Entertainment"),
                       ("IKEA", "Groceries"), ("Mall Shop", "Dining")]
WRONG_CATEGORY_TRUE = "Shopping"


@dataclass
class BankTxn:
    bank_txn_id: str
    user_id: str
    amount_usd: float
    merchant: str
    category: str
    event_date: str  # YYYY-MM-DD
    created_at: str  # ISO timestamp when the bank booked it (used by ?since=)

    def to_dict(self) -> dict:
        return asdict(self)


def read_csv(path: str) -> list[dict]:
    """Read a CSV using only the first N named header columns (some rows have extra trailing cells)."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.reader(fh))
    header = rows[0]
    n = len(header)
    out = []
    for row in rows[1:]:
        row = (row + [""] * n)[:n]
        out.append(dict(zip(header, row)))
    return out


def load_showcase_ids(data_dir: str) -> list[str]:
    with open(os.path.join(data_dir, "showcase.json"), encoding="utf-8-sig") as fh:
        return [u["user_id"] for u in json.load(fh)["users"]]


class Ledger:
    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        self.lock = threading.RLock()
        self.rng = random.Random(7)
        self.txns: dict[str, BankTxn] = {}
        self.order: list[str] = []          # bank_txn_ids in creation order
        self.as_of: dict[str, str] = {}     # user -> latest seeded transaction date
        self.next_n = 1
        self.users: list[str] = load_showcase_ids(data_dir)
        self.seed()

    # ---- seeding -------------------------------------------------------
    def seed(self, user_id: str | None = None) -> None:
        """(Re)load transactions from CSV. With user_id, only that user is reset."""
        with self.lock:
            targets = [user_id] if user_id else list(self.users)
            if user_id is None:
                self.txns, self.order, self.as_of, self.next_n = {}, [], {}, 1
            else:
                for tid in [t for t in self.order if self.txns[t].user_id == user_id]:
                    del self.txns[tid]
                self.order = [t for t in self.order if t in self.txns]
            rows = read_csv(os.path.join(self.data_dir, "app_events.csv"))
            for r in rows:
                if r["event_type"] != "transaction" or r["user_id"] not in targets:
                    continue
                t = BankTxn(
                    bank_txn_id=r["event_id"], user_id=r["user_id"],
                    amount_usd=round(float(r["amount_usd"]), 2), merchant=r["merchant"],
                    category=r["category"], event_date=r["event_date"],
                    created_at=f"{r['event_date']}T00:00:00+00:00",
                )
                self.txns[t.bank_txn_id] = t
                self.order.append(t.bank_txn_id)
                if t.event_date > self.as_of.get(t.user_id, ""):
                    self.as_of[t.user_id] = t.event_date

    # ---- queries -------------------------------------------------------
    def has_user(self, user_id: str) -> bool:
        return user_id in self.users

    def user_txns(self, user_id: str, since: datetime | None = None) -> list[BankTxn]:
        with self.lock:
            items = [self.txns[t] for t in self.order if self.txns[t].user_id == user_id]
        if since is not None:
            items = [t for t in items if datetime.fromisoformat(t.created_at) >= since]
        return items

    def latest(self, user_id: str) -> BankTxn | None:
        items = self.user_txns(user_id)
        return items[-1] if items else None

    # ---- creation ------------------------------------------------------
    def _new_id(self) -> str:
        tid = f"E9{self.next_n:04d}"
        self.next_n += 1
        return tid

    def create(self, user_id: str, merchant: str | None = None, amount_usd: float | None = None,
               category: str | None = None, event_date: str | None = None) -> BankTxn:
        """Book a new transaction at the bank (dated on the user's 'today')."""
        with self.lock:
            if merchant is None:
                cat = category if category in POOL else self.rng.choice(list(POOL))
                merchant, lo, hi = self.rng.choice(POOL[cat])
                category = cat
            else:
                category = category or self._category_of(merchant)
                lo, hi = 5, 60
            if amount_usd is None:
                amount_usd = round(self.rng.uniform(lo, hi), 2)
            t = BankTxn(
                bank_txn_id=self._new_id(), user_id=user_id, amount_usd=round(float(amount_usd), 2),
                merchant=merchant, category=category,
                event_date=event_date or self.as_of.get(user_id, datetime.now(timezone.utc).date().isoformat()),
                created_at=datetime.now(timezone.utc).isoformat(),
            )
            self.txns[t.bank_txn_id] = t
            self.order.append(t.bank_txn_id)
            return t

    def _category_of(self, merchant: str) -> str:
        for cat, items in POOL.items():
            if any(m.lower() == merchant.lower() for m, _, _ in items):
                return cat
        return "Shopping"

    def create_wrong_category(self, user_id: str, merchant: str | None, amount_usd: float | None,
                              wrong_category: str | None) -> BankTxn:
        with self.lock:
            if merchant is None:
                merchant, default_wrong = self.rng.choice(WRONG_CATEGORY_POOL)
            else:
                default_wrong = "Groceries"
            return self.create(user_id, merchant=merchant, amount_usd=amount_usd or round(self.rng.uniform(15, 90), 2),
                               category=wrong_category or default_wrong)

    def clone_fuzzy(self, original: BankTxn) -> BankTxn:
        """Same amount / merchant / date as the original, but a new bank id."""
        with self.lock:
            t = BankTxn(
                bank_txn_id=self._new_id(), user_id=original.user_id, amount_usd=original.amount_usd,
                merchant=original.merchant, category=original.category, event_date=original.event_date,
                created_at=datetime.now(timezone.utc).isoformat(),
            )
            self.txns[t.bank_txn_id] = t
            self.order.append(t.bank_txn_id)
            return t
