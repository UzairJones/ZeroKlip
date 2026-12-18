"""A small background thread: generates due recurring invoices and tidies expired sessions.

Runs hourly inside the API process (disable with ZEROKLIP_SCHEDULER=false if you run
several workers and trigger `zeroklip run-recurring` from cron instead).
"""
from __future__ import annotations

import logging
import threading

from zeroklip.db import session_scope
from zeroklip.services import auth, recurring
from zeroklip.services.audit import Actor

log = logging.getLogger("zeroklip.scheduler")
_stop = threading.Event()
_thread: threading.Thread | None = None
INTERVAL_SECONDS = 3600


def tick() -> None:
    try:
        with session_scope(write=True) as db:
            created = recurring.run_due(db, Actor.system("scheduler"))
            purged = auth.purge_expired_sessions(db)
        if created or purged:
            log.info("scheduler: %d recurring invoices, %d expired sessions removed", len(created), purged)
    except Exception:  # pragma: no cover - logged, retried next hour
        log.exception("scheduler tick failed")


def _loop() -> None:  # pragma: no cover - timing loop
    while not _stop.wait(5):
        tick()
        if _stop.wait(INTERVAL_SECONDS):
            break


def start() -> None:  # pragma: no cover
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="zeroklip-scheduler", daemon=True)
    _thread.start()


def stop() -> None:  # pragma: no cover
    _stop.set()
