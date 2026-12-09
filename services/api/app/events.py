"""Pipeline events: stored in the DB, streamed over SSE and logged to stdout as readable emoji lines."""
import asyncio
import logging
import sys
import threading
import time
import uuid

from sqlalchemy import select

from .db import SessionLocal
from .models import EventRow

EMOJI = {
    "WEBHOOK_RECEIVED": "📥", "SIGNATURE_OK": "🔏", "SIGNATURE_INVALID": "🚫", "TXN_STORED": "💾",
    "DUPLICATE_BLOCKED": "🛡️", "SUSPECTED_DUPLICATE": "🕵️", "DUPLICATE_CONFIRMED": "🗑️", "DUPLICATE_REJECTED": "↩️",
    "CATEGORIZED": "🏷️", "CATEGORY_CORRECTED": "✏️", "RULE_LEARNED": "🎓", "RECATEGORIZED": "🔄",
    "MANUAL_TXN": "➕", "GAP_DETECTED": "🔍", "RECONCILE_STARTED": "⏱️", "RECONCILED": "🔁",
    "RECONCILE_OK": "✔️", "LEDGER_EXTRA": "⚠️", "RECONCILE_ERROR": "❌",
    "INSIGHT_REQUESTED": "💡", "AGGREGATES_READY": "📊", "TRUST_CHECK": "🤝", "GEMINI_CALL": "🧠",
    "GEMINI_ERROR": "❌", "FACTCHECK_PASSED": "✅", "FACTCHECK_FAILED": "❎", "REGENERATING": "♻️",
    "FALLBACK_TEMPLATE": "📄", "INSIGHT_READY": "💡",
    "CHAT_QUESTION": "💬", "GUARD_CALL": "🛂", "GUARD_PASSED": "🟢", "GUARD_BLOCKED": "⛔", "GUARD_ERROR": "❌",
    "INTENT_DETECTED": "🎯", "CHAT_ANSWER": "💬", "RATE_LIMITED": "⏳",
    "DEMO_RESET": "🧹", "STARTUP": "🚀", "TESTCASE_STARTED": "🧪", "TESTCASE_FINISHED": "🏁",
}

logger = logging.getLogger("pocket.events")
if not logger.handlers:
    _h = logging.StreamHandler(sys.stdout)
    _h.setFormatter(logging.Formatter("%(asctime)s %(message)s", datefmt="%H:%M:%S"))
    logger.addHandler(_h)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def to_dict(row: EventRow) -> dict:
    return {"id": row.id, "ts": row.ts.isoformat(), "type": row.type, "emoji": EMOJI.get(row.type, "•"),
            "user_id": row.user_id, "level": row.level, "message": row.message, "data": row.data or {}}


class EventBus:
    def __init__(self):
        self._subs: set[asyncio.Queue] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()

    def attach_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        with self._lock:
            self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._subs.discard(q)

    @staticmethod
    def _put(q: asyncio.Queue, ev: dict) -> None:
        try:
            q.put_nowait(ev)
        except asyncio.QueueFull:
            pass

    def emit(self, type_: str, message: str = "", user_id: str | None = None, data: dict | None = None,
             level: str = "info") -> dict:
        """Persist, log and broadcast one pipeline event. Safe to call from any thread."""
        with SessionLocal() as s:
            row = EventRow(type=type_, user_id=user_id, level=level, message=message, data=data or {})
            s.add(row)
            s.commit()
            ev = to_dict(row)
        logger.info("%s %s %s %s", ev["emoji"], type_, user_id or "-", message)
        if self._loop is not None:
            with self._lock:
                subs = list(self._subs)
            for q in subs:
                self._loop.call_soon_threadsafe(self._put, q, ev)
        return ev

    @staticmethod
    def history(limit: int = 100, user_id: str | None = None, since_id: int | None = None) -> list[dict]:
        """Newest-first when since_id is None, otherwise oldest-first events newer than since_id."""
        with SessionLocal() as s:
            q = select(EventRow)
            if user_id:
                q = q.where((EventRow.user_id == user_id) | (EventRow.user_id.is_(None)))
            if since_id is not None:
                q = q.where(EventRow.id > since_id).order_by(EventRow.id.asc())
            else:
                q = q.order_by(EventRow.id.desc())
            rows = s.scalars(q.limit(limit)).all()
            return [to_dict(r) for r in rows]


bus = EventBus()


class Trace:
    """Collects the pipeline steps of one chat answer / insight so the UI can draw a timeline."""

    def __init__(self, user_id: str, kind: str):
        self.id = uuid.uuid4().hex[:8]
        self.user_id = user_id
        self.kind = kind
        self.steps: list[dict] = []
        self._t0 = time.perf_counter()

    def step(self, type_: str, message: str, status: str = "ok", ms: int | None = None,
             data: dict | None = None) -> None:
        level = {"ok": "info", "blocked": "warn", "warn": "warn", "error": "error"}.get(status, "info")
        payload = {"trace_id": self.id, "kind": self.kind, **(data or {})}
        if ms is not None:
            payload["ms"] = ms
        bus.emit(type_, message, self.user_id, payload, level)
        self.steps.append({"step": type_, "status": status, "message": message, "ms": ms,
                           "at_ms": int((time.perf_counter() - self._t0) * 1000)})

    def total_ms(self) -> int:
        return int((time.perf_counter() - self._t0) * 1000)
