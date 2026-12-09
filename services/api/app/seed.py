"""Seed the api database from the Pocket CSV export (showcase users only, plus dataset-wide benchmarks)."""
import csv
import json
import os
import statistics
from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .config import CATEGORIES, settings
from .dedup import merchant_key
from .models import (Benchmark, ChatMessage, EventRow, Insight, LlmCall, PocketEvent, PocketInsight,
                     ReconciliationRun, Rule, Transaction, User)


def read_csv(name: str) -> list[dict]:
    """Read a CSV using only the first N named header columns (some rows carry extra trailing cells)."""
    with open(os.path.join(settings.data_dir, name), newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.reader(fh))
    header = rows[0]
    n = len(header)
    return [dict(zip(header, (row + [""] * n)[:n])) for row in rows[1:]]


def _d(value: str) -> date | None:
    return date.fromisoformat(value) if value else None


def showcase_users() -> list[dict]:
    with open(os.path.join(settings.data_dir, "showcase.json"), encoding="utf-8-sig") as fh:
        return json.load(fh)["users"]


def compute_benchmarks(events: list[dict]) -> list[Benchmark]:
    """Median across all Pocket users of (category spend / total spend) * 100."""
    spend: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for e in events:
        if e["event_type"] == "transaction":
            spend[e["user_id"]][e["category"]] += Decimal(e["amount_usd"])
    out = []
    for cat in CATEGORIES:
        shares = []
        for per_cat in spend.values():
            total = sum(per_cat.values())
            if total > 0:
                shares.append(float(per_cat.get(cat, Decimal(0)) / total * 100))
        median = statistics.median(shares) if shares else 0.0
        out.append(Benchmark(category=cat, median_share_pct=Decimal(str(round(median, 1))), users_counted=len(shares)))
    return out


def load_benchmarks(events: list[dict]) -> list[Benchmark]:
    """Prefer data/benchmarks.csv: medians precomputed over all 400 Pocket users.
    The public repo ships only the showcase users' rows, so computing from events would skew the medians."""
    if os.path.exists(os.path.join(settings.data_dir, "benchmarks.csv")):
        return [Benchmark(category=r["category"], median_share_pct=Decimal(r["median_share_pct"]),
                          users_counted=int(r["users_counted"])) for r in read_csv("benchmarks.csv")]
    return compute_benchmarks(events)


def clear_user_data(db: Session, user_id: str) -> None:
    for model in (Transaction, Rule, Insight, ChatMessage, PocketInsight, PocketEvent):
        db.execute(delete(model).where(model.user_id == user_id))


def seed_user(db: Session, meta: dict, users_csv: dict[str, dict], events: list[dict], insights: list[dict]) -> None:
    uid = meta["user_id"]
    clear_user_data(db, uid)
    mine = [e for e in events if e["user_id"] == uid]
    txn_rows = [e for e in mine if e["event_type"] == "transaction"]
    as_of = max(date.fromisoformat(e["event_date"]) for e in txn_rows)
    u = users_csv.get(uid, {})
    user = db.get(User, uid)
    if user is None:
        user = User(user_id=uid)
        db.add(user)
    user.label, user.reason = meta["label"], meta["reason"]
    user.country, user.onboarding_goal = u.get("country", ""), u.get("onboarding_goal", "")
    user.signup_date, user.cancel_reason, user.as_of = _d(u.get("signup_date", "")), u.get("cancel_reason", ""), as_of
    db.flush()

    txns = []
    for r in txn_rows:
        ed = date.fromisoformat(r["event_date"])
        imported = _d(r["imported_date"]) or ed
        gap = (imported - ed).days
        txns.append(Transaction(
            user_id=uid, bank_txn_id=r["event_id"], event_date=ed, amount=Decimal(r["amount_usd"]),
            merchant=r["merchant"], category=r["category"], category_source="bank", status="active", source="bank",
            recovered=gap > 0, gap_days=gap if gap > 0 else None, imported_date=imported, webhook_hits=1))
    db.add_all(txns)

    # Existing user corrections become learned rules (latest correction per merchant wins) and are applied.
    corrections = sorted((e for e in mine if e["event_type"] == "category_corrected"),
                         key=lambda e: (e["event_date"], e["event_id"]))
    latest: dict[str, dict] = {}
    for c in corrections:
        latest[merchant_key(c["merchant"])] = c
    for key, c in latest.items():
        target = c["corrected_category"]
        db.add(Rule(user_id=uid, merchant_key=key, merchant=c["merchant"], category=target,
                    origin="seed_correction", learned_from_txn=c["related_id"] or None, hits=0))
        for t in txns:
            if merchant_key(t.merchant) == key and t.category != target:
                t.original_category = t.original_category or t.category
                t.category, t.category_source = target, "rule"

    for e in mine:
        if e["event_type"] in ("transaction", "ai_insight_open"):
            continue
        db.add(PocketEvent(
            event_id=e["event_id"], user_id=uid, event_date=date.fromisoformat(e["event_date"]),
            event_type=e["event_type"], amount=Decimal(e["amount_usd"]) if e["amount_usd"] else None,
            merchant=e["merchant"], category=e["category"], corrected_category=e["corrected_category"],
            note=e["note"], related_id=e["related_id"], severity=e["severity"], imported_date=_d(e["imported_date"])))
    for i in insights:
        if i["user_id"] == uid:
            db.add(PocketInsight(
                insight_id=i["insight_id"], user_id=uid, generated_date=date.fromisoformat(i["generated_date"]),
                insight_type=i["insight_type"], window_days=int(i["window_days"]), category=i["category"],
                claimed_amount=Decimal(i["claimed_amount_usd"]), insight_text=i["insight_text"],
                user_feedback=i["user_feedback"]))


def seed_all(db: Session, wipe: bool = False) -> dict:
    """Seed everything. With wipe=True every table is emptied first (demo reset)."""
    if wipe:
        for model in (Transaction, Rule, Insight, ChatMessage, PocketInsight, PocketEvent, LlmCall,
                      ReconciliationRun, EventRow, Benchmark, User):
            db.execute(delete(model))
        db.commit()
    events = read_csv("app_events.csv")
    insights = read_csv("ai_insights.csv")
    users_csv = {u["user_id"]: u for u in read_csv("users.csv")}
    meta = showcase_users()
    for m in meta:
        seed_user(db, m, users_csv, events, insights)
    db.execute(delete(Benchmark))
    db.add_all(load_benchmarks(events))
    db.commit()
    return {"users": len(meta), "transactions": db.scalar(select(func.count()).select_from(Transaction))}


def reset_user(db: Session, user_id: str) -> None:
    """Restore one user's ledger, rules, insights and chat to the seeded state."""
    meta = next((m for m in showcase_users() if m["user_id"] == user_id), None)
    if meta is None:
        raise KeyError(user_id)
    seed_user(db, meta, {u["user_id"]: u for u in read_csv("users.csv")}, read_csv("app_events.csv"),
              read_csv("ai_insights.csv"))
    db.commit()


def is_seeded(db: Session) -> bool:
    return (db.scalar(select(func.count()).select_from(User)) or 0) > 0
