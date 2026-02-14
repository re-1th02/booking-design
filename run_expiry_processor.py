#!/usr/bin/env python3
"""
Run the expiry window processor every 10 seconds in a dedicated process.

Fetches the latest expired 10s window from Redis, updates each booking's status to FAILED
and recalculates available seats (lock + recalc) for affected flight instances.

Usage:
  python run_expiry_processor.py
  Ensure DATABASE_URL and REDIS_URL (optional, default redis://localhost:6379/0) are set.
"""
import logging
import os
import signal
import sys
import time

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

logging.basicConfig(
    level=getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("expiry_processor_worker")

WINDOW_INTERVAL_SECONDS = 10


def main():
    import models  # noqa: F401 - register ORM models

    from database.connection import SessionLocal
    from services.booking_reconciler import BookingReconciler

    db = SessionLocal()
    service = BookingReconciler(db)
    running = True

    def shutdown(sig=None, _frame=None):
        nonlocal running
        logger.info("Shutting down expiry processor (signal=%s)", sig)
        running = False

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, shutdown)
        except (ValueError, OSError):
            pass

    logger.info(
        "Expiry processor started. Processing latest expired window every %ss until SIGTERM/SIGINT.",
        WINDOW_INTERVAL_SECONDS,
    )
    while running:
        try:
            result = service.run_once()
            if result.get("processed") or result.get("errors") or result.get("windows_processed"):
                logger.info(
                    "expiry_processor windows=%s processed=%s skipped=%s errors=%s",
                    result.get("windows_processed", 0),
                    result.get("processed", 0),
                    result.get("skipped", 0),
                    result.get("errors", 0),
                )
        except Exception as e:
            logger.exception("expiry_processor run_once failed: %s", e)
        for _ in range(WINDOW_INTERVAL_SECONDS):
            if not running:
                break
            time.sleep(1)
    db.close()
    logger.info("Expiry processor stopped.")


if __name__ == "__main__":
    main()
