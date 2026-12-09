"""Mutable process-wide state (kept tiny and explicit)."""
import threading
import time

started_ts: float = time.time()
last_reconcile_ts: float | None = None   # unix time of the last successful reconciliation
scheduler = None                          # APScheduler BackgroundScheduler, set in main.lifespan
reconcile_job_id = "reconcile"
reconcile_lock = threading.Lock()         # one reconciliation (or reset) at a time
gap_state: dict[str, int] = {}            # user_id -> missing count already announced via GAP_DETECTED
