#!/usr/bin/env python3
"""
Run PaymentChecker.go() in a dedicated process (e.g. another container).

Uses asyncio: set_event_loop, then run_until_complete(service.go()).
go() runs check_all_pending_payments in a loop with sleep, so the process runs until killed.

Usage:
  python run_payment_checker.py
  Or as container CMD: same (ensure DATABASE_URL and optional PSP_* are set).
"""
import asyncio
import logging
import os
import signal
import sys

# Load .env before importing app modules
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
logger = logging.getLogger("payment_checker_worker")

def main():
    # Register all ORM models so SQLAlchemy can resolve relationships (e.g. Booking -> User)
    import models  # noqa: F401

    from database.connection import SessionLocal
    from services.payment_checker import PaymentChecker

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    db = SessionLocal()
    service = PaymentChecker(db)

    async def run_go():
        await service.go(batch_size=100)

    task = loop.create_task(run_go())

    def shutdown(sig=None):
        logger.info("Shutting down payment checker (signal=%s)", sig)
        task.cancel()

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, lambda s=sig: shutdown(s))
        except NotImplementedError:
            pass  # e.g. Windows

    logger.info("Payment checker worker started. Running until SIGTERM/SIGINT.")
    try:
        loop.run_until_complete(task)
    except asyncio.CancelledError:
        pass
    finally:
        db.close()
        loop.close()
    logger.info("Payment checker worker stopped.")


if __name__ == "__main__":
    main()
