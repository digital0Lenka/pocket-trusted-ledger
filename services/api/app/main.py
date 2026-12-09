"""Pocket Trusted Ledger API."""
import asyncio
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import runtime, scheduler, seed
from .config import settings
from .db import Base, SessionLocal, engine
from .events import bus
from .routes import feats, router
from .webhook import router as webhook_router


def _wait_for_db(retries: int = 30) -> None:
    from sqlalchemy import text
    for i in range(retries):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return
        except Exception:
            time.sleep(1)
    raise RuntimeError("database not reachable")


@asynccontextmanager
async def lifespan(app: FastAPI):
    bus.attach_loop(asyncio.get_running_loop())
    _wait_for_db()
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if not seed.is_seeded(db):
            info = seed.seed_all(db)
            bus.emit("STARTUP", f"seeded {info['users']} showcase users, {info['transactions']} transactions")
        else:
            bus.emit("STARTUP", "database already seeded")
    f = feats()
    bus.emit("STARTUP", "AI insights " + ("ENABLED (model " + settings.gemini_model + ")" if f["insights"]
                                         else "DISABLED: " + f["reasons"]["insights"]))
    bus.emit("STARTUP", "AI chat " + (f"ENABLED ({f['guard']} guard + Gemini)" if f["chat"] else "DISABLED: " + f["reasons"]["chat"]))
    runtime.started_ts = time.time()
    scheduler.start()
    bus.emit("STARTUP", f"reconciliation every {settings.reconcile_interval_seconds}s; CORS origin {settings.web_origin}")
    yield
    scheduler.stop()


app = FastAPI(title="Pocket Trusted Ledger API", version="1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.web_origin.split(",") if o.strip()],
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(router)
app.include_router(webhook_router)


@app.get("/health")
def health():
    return {"status": "ok"}
