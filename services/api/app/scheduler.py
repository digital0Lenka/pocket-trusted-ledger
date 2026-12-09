"""APScheduler wiring for the periodic reconciliation job."""
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.background import BackgroundScheduler

from . import runtime
from .config import settings
from .reconcile import run_reconcile


def start() -> None:
    sched = BackgroundScheduler(timezone="UTC")
    sched.add_job(run_reconcile, "interval", seconds=settings.reconcile_interval_seconds, id=runtime.reconcile_job_id,
                  kwargs={"trigger": "scheduled"}, max_instances=1, coalesce=True,
                  next_run_time=datetime.now(timezone.utc) + timedelta(seconds=min(5, settings.reconcile_interval_seconds)))
    sched.start()
    runtime.scheduler = sched


def stop() -> None:
    if runtime.scheduler:
        runtime.scheduler.shutdown(wait=False)
        runtime.scheduler = None


def _job():
    return runtime.scheduler.get_job(runtime.reconcile_job_id) if runtime.scheduler else None


def auto_enabled() -> bool:
    job = _job()
    return bool(job and job.next_run_time is not None)


def set_auto(enabled: bool) -> bool:
    job = _job()
    if job is None:
        return False
    if enabled and job.next_run_time is None:
        job.resume()
    elif not enabled and job.next_run_time is not None:
        job.pause()
    return auto_enabled()


def status() -> dict:
    job = _job()
    nxt = job.next_run_time if job else None
    now = datetime.now(timezone.utc)
    return {"interval_seconds": settings.reconcile_interval_seconds, "auto_enabled": nxt is not None,
            "next_run_at": nxt.isoformat() if nxt else None,
            "seconds_until_next": max(0, int((nxt - now).total_seconds())) if nxt else None,
            "last_success_at": datetime.fromtimestamp(runtime.last_reconcile_ts, timezone.utc).isoformat()
            if runtime.last_reconcile_ts else None}
