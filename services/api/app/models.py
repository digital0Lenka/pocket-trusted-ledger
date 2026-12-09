"""SQLAlchemy 2 models."""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (JSON, BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    user_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    label: Mapped[str] = mapped_column(String(80), default="")
    reason: Mapped[str] = mapped_column(Text, default="")
    country: Mapped[str] = mapped_column(String(8), default="")
    onboarding_goal: Mapped[str] = mapped_column(String(32), default="")
    signup_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    cancel_reason: Mapped[str] = mapped_column(String(64), default="")
    as_of: Mapped[date] = mapped_column(Date)  # the user's "today": latest seeded transaction date


class Transaction(Base):
    __tablename__ = "transactions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), index=True)
    bank_txn_id: Mapped[str | None] = mapped_column(String(32), unique=True, nullable=True)
    event_date: Mapped[date] = mapped_column(Date, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    merchant: Mapped[str] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(32))
    category_source: Mapped[str] = mapped_column(String(16), default="bank")  # bank|rule|static|gemini|manual|default|user
    original_category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="active")  # active|suspected_duplicate|duplicate_confirmed
    source: Mapped[str] = mapped_column(String(16), default="bank")  # bank|manual
    recovered: Mapped[bool] = mapped_column(Boolean, default=False)
    gap_days: Mapped[int | None] = mapped_column(Integer, nullable=True)       # seed: imported_date - event_date
    recovered_lag_s: Mapped[int | None] = mapped_column(Integer, nullable=True)  # reconcile: seconds the txn was missing
    imported_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    duplicate_of: Mapped[str | None] = mapped_column(String(32), nullable=True)
    webhook_hits: Mapped[int] = mapped_column(Integer, default=1)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Rule(Base):
    __tablename__ = "rules"
    __table_args__ = (UniqueConstraint("user_id", "merchant_key"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), index=True)
    merchant_key: Mapped[str] = mapped_column(String(80))
    merchant: Mapped[str] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(32))
    origin: Mapped[str] = mapped_column(String(24), default="user_correction")  # user_correction|seed_correction
    learned_from_txn: Mapped[str | None] = mapped_column(String(32), nullable=True)
    hits: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EventRow(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    type: Mapped[str] = mapped_column(String(40))
    user_id: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    level: Mapped[str] = mapped_column(String(8), default="info")
    message: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class ReconciliationRun(Base):
    __tablename__ = "reconciliation_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trigger: Mapped[str] = mapped_column(String(16))  # scheduled|manual|testcase|startup
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    users_checked: Mapped[int] = mapped_column(Integer, default=0)
    missing_found: Mapped[int] = mapped_column(Integer, default=0)
    recovered: Mapped[int] = mapped_column(Integer, default=0)
    suspected_duplicates: Mapped[int] = mapped_column(Integer, default=0)
    extra_in_ledger: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(12), default="ok")  # ok|error
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class Insight(Base):
    __tablename__ = "insights"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    as_of: Mapped[date] = mapped_column(Date)
    window_days: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(160))
    text: Mapped[str] = mapped_column(Text)
    amounts_used: Mapped[list] = mapped_column(JSON, default=list)
    completeness: Mapped[dict] = mapped_column(JSON, default=dict)
    warning: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    factcheck: Mapped[dict] = mapped_column(JSON, default=dict)
    aggregates: Mapped[dict] = mapped_column(JSON, default=dict)
    model: Mapped[str] = mapped_column(String(64), default="")
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), index=True)
    role: Mapped[str] = mapped_column(String(12))  # user|assistant
    content: Mapped[str] = mapped_column(Text)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LlmCall(Base):
    __tablename__ = "llm_calls"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    kind: Mapped[str] = mapped_column(String(16))  # insight|chat|categorize
    model: Mapped[str] = mapped_column(String(64))
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)


class PocketInsight(Base):
    """The original insight Pocket showed (from ai_insights.csv), kept for the before/after comparison."""
    __tablename__ = "pocket_insights"
    insight_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), index=True)
    generated_date: Mapped[date] = mapped_column(Date)
    insight_type: Mapped[str] = mapped_column(String(32))
    window_days: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(32))
    claimed_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    insight_text: Mapped[str] = mapped_column(Text)
    user_feedback: Mapped[str] = mapped_column(String(16), default="")


class PocketEvent(Base):
    """Raw non-transaction rows from app_events.csv (duplicates, sync failures, corrections, tickets)."""
    __tablename__ = "pocket_events"
    event_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), index=True)
    event_date: Mapped[date] = mapped_column(Date)
    event_type: Mapped[str] = mapped_column(String(32))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    merchant: Mapped[str] = mapped_column(String(80), default="")
    category: Mapped[str] = mapped_column(String(32), default="")
    corrected_category: Mapped[str] = mapped_column(String(32), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    related_id: Mapped[str] = mapped_column(String(16), default="")
    severity: Mapped[str] = mapped_column(String(12), default="")
    imported_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class Benchmark(Base):
    """Dataset-wide median share of spend per category (across all 400 Pocket users)."""
    __tablename__ = "benchmarks"
    category: Mapped[str] = mapped_column(String(32), primary_key=True)
    median_share_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    users_counted: Mapped[int] = mapped_column(Integer, default=0)
