"""Analytics over the Trusted Ledger. Only `active` transactions count: suspected/confirmed duplicates are excluded."""
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .dedup import merchant_key
from .models import Benchmark, Transaction, User

SUBSCRIPTION_MERCHANTS = ["Spotify", "Netflix", "Internet Plan", "Mobile Plan", "Energy Co", "Water Utility", "Steam"]
_SUBS = {merchant_key(m) for m in SUBSCRIPTION_MERCHANTS}


def money(x) -> float:
    return float(Decimal(x or 0).quantize(Decimal("0.01")))


def window(as_of: date, days: int) -> tuple[date, date]:
    """Inclusive date window of `days` days ending at as_of."""
    return as_of - timedelta(days=days - 1), as_of


def user_as_of(db: Session, user_id: str) -> date:
    u = db.get(User, user_id)
    if u is None:
        raise KeyError(user_id)
    return u.as_of


def category_totals(db: Session, user_id: str, start: date, end: date) -> dict[str, tuple[Decimal, int]]:
    rows = db.execute(
        select(Transaction.category, func.coalesce(func.sum(Transaction.amount), 0), func.count())
        .where(Transaction.user_id == user_id, Transaction.status == "active",
               Transaction.event_date >= start, Transaction.event_date <= end)
        .group_by(Transaction.category)).all()
    return {c: (Decimal(s), n) for c, s, n in rows}


def benchmarks(db: Session) -> dict[str, float]:
    return {b.category: float(b.median_share_pct) for b in db.scalars(select(Benchmark)).all()}


def _pct_change(cur: Decimal, prior: Decimal) -> float | None:
    return round(float((cur - prior) / prior * 100), 1) if prior > 0 else None


def by_category(db: Session, user_id: str, days: int, as_of: date) -> list[dict]:
    start, end = window(as_of, days)
    pstart, pend = window(start - timedelta(days=1), days)
    cur, prior, bench = category_totals(db, user_id, start, end), category_totals(db, user_id, pstart, pend), benchmarks(db)
    total = sum((v[0] for v in cur.values()), Decimal(0))
    out = []
    for cat, (amt, n) in cur.items():
        p = prior.get(cat, (Decimal(0), 0))[0]
        out.append({"category": cat, "amount_usd": money(amt), "txn_count": n,
                    "share_pct": round(float(amt / total * 100), 1) if total else 0.0,
                    "prior_amount_usd": money(p), "change_pct": _pct_change(amt, p),
                    "benchmark_share_pct": bench.get(cat, 0.0)})
    return sorted(out, key=lambda r: r["amount_usd"], reverse=True)


def excluded_duplicates(db: Session, user_id: str, start: date, end: date) -> dict:
    n, amt = db.execute(select(func.count(), func.coalesce(func.sum(Transaction.amount), 0)).where(
        Transaction.user_id == user_id, Transaction.status.in_(["suspected_duplicate", "duplicate_confirmed"]),
        Transaction.event_date >= start, Transaction.event_date <= end)).one()
    return {"count": n, "amount_usd": money(amt)}


def summary(db: Session, user_id: str, days: int = 30, as_of: date | None = None) -> dict:
    as_of = as_of or user_as_of(db, user_id)
    start, end = window(as_of, days)
    pstart, pend = window(start - timedelta(days=1), days)
    cur = category_totals(db, user_id, start, end)
    prior = category_totals(db, user_id, pstart, pend)
    total = sum((v[0] for v in cur.values()), Decimal(0))
    ptotal = sum((v[0] for v in prior.values()), Decimal(0))
    cats = by_category(db, user_id, days, as_of)
    return {
        "user_id": user_id, "as_of": as_of.isoformat(), "days": days,
        "window": {"from": start.isoformat(), "to": end.isoformat()},
        "total_spend_usd": money(total), "txn_count": sum(v[1] for v in cur.values()),
        "avg_daily_usd": money(total / days),
        "prior": {"from": pstart.isoformat(), "to": pend.isoformat(), "total_spend_usd": money(ptotal),
                  "txn_count": sum(v[1] for v in prior.values())},
        "change_pct": _pct_change(total, ptotal),
        "top_category": cats[0]["category"] if cats else None,
        "by_category": cats,
        "excluded_duplicates": excluded_duplicates(db, user_id, start, end),
    }


def trend(db: Session, user_id: str, days: int = 30, as_of: date | None = None) -> dict:
    as_of = as_of or user_as_of(db, user_id)
    start, end = window(as_of, days)
    rows = db.execute(
        select(Transaction.event_date, func.sum(Transaction.amount), func.count())
        .where(Transaction.user_id == user_id, Transaction.status == "active",
               Transaction.event_date >= start, Transaction.event_date <= end)
        .group_by(Transaction.event_date)).all()
    by_day = {d: (Decimal(s), n) for d, s, n in rows}
    series = []
    for i in range(days):
        d = start + timedelta(days=i)
        amt, n = by_day.get(d, (Decimal(0), 0))
        series.append({"date": d.isoformat(), "amount_usd": money(amt), "txn_count": n})
    return {"user_id": user_id, "as_of": as_of.isoformat(), "days": days, "series": series}


def recurring(db: Session, user_id: str, as_of: date) -> list[dict]:
    """Latest payment per subscription-like merchant seen in the last 90 days."""
    start = as_of - timedelta(days=89)
    txns = db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.status == "active",
        Transaction.event_date >= start, Transaction.event_date <= as_of).order_by(Transaction.event_date)).all()
    latest: dict[str, Transaction] = {}
    for t in txns:
        if merchant_key(t.merchant) in _SUBS:
            latest[merchant_key(t.merchant)] = t
    return [{"merchant": t.merchant, "category": t.category, "last_amount_usd": money(t.amount),
             "last_date": t.event_date.isoformat()} for t in sorted(latest.values(), key=lambda x: x.amount, reverse=True)]


def top_merchants(db: Session, user_id: str, days: int, as_of: date, limit: int = 5) -> list[dict]:
    start, end = window(as_of, days)
    rows = db.execute(
        select(Transaction.merchant, func.sum(Transaction.amount), func.count())
        .where(Transaction.user_id == user_id, Transaction.status == "active",
               Transaction.event_date >= start, Transaction.event_date <= end)
        .group_by(Transaction.merchant).order_by(func.sum(Transaction.amount).desc()).limit(limit)).all()
    return [{"merchant": m, "amount_usd": money(s), "txn_count": n} for m, s, n in rows]


def build_facts(db: Session, user_id: str, days: int, as_of: date, completeness: dict) -> dict:
    """Verified aggregates handed to the model. Key naming matters: *_usd / *_pct are checked by the fact-checker."""
    s = summary(db, user_id, days, as_of)
    return {
        "user_id": user_id, "as_of": s["as_of"], "window_days": days,
        "total_spend_usd": s["total_spend_usd"], "prior_total_spend_usd": s["prior"]["total_spend_usd"],
        "change_pct": s["change_pct"], "avg_daily_usd": s["avg_daily_usd"],
        "by_category": s["by_category"],
        "top_merchants": top_merchants(db, user_id, days, as_of),
        "recurring": recurring(db, user_id, as_of),
        "excluded_suspected_duplicates": s["excluded_duplicates"],
        "completeness": {"status": completeness["status"], "reasons": [r["message"] for r in completeness["reasons"]]},
    }
