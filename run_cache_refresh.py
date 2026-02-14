#!/usr/bin/env python3
"""
Run FlightSearchRefreshService.refresh_prioritized() in a loop (e.g. dedicated container).

Polls Redis for invalidated and hot-stale specs and warms the route cache.
Runs until killed (SIGTERM/SIGINT).

Usage:
  python run_cache_refresh.py
  Env: DATABASE_URL, REDIS_URL (optional, default redis://localhost:6379/0),
       CACHE_REFRESH_INTERVAL_SECONDS (optional, default 60),
       LOG_LEVEL (optional).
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
logger = logging.getLogger("cache_refresh_worker")


def main():
    from database.connection import SessionLocal
    from cache.redis_route_cache import RedisRouteCache
    from config import settings
    from services.flight_search_refresh_service import FlightSearchRefreshService

    interval_sec = int(os.environ.get("CACHE_REFRESH_INTERVAL_SECONDS", "60"))
    limit_invalidated = int(os.environ.get("CACHE_REFRESH_LIMIT_INVALIDATED", "500"))
    limit_hot_stale = int(os.environ.get("CACHE_REFRESH_LIMIT_HOT_STALE", "200"))

    route_cache = RedisRouteCache(
        redis_url=settings.REDIS_URL,
        ttl_seconds=settings.ROUTE_CACHE_TTL_SECONDS,
    )
    if not route_cache.is_available:
        logger.warning("Redis not available at %s; cache refresh will retry each interval", settings.REDIS_URL)

    shutdown_requested = False

    def on_signal(sig=None):
        nonlocal shutdown_requested
        logger.info("Shutdown requested (signal=%s)", sig)
        shutdown_requested = True

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, lambda s=sig: on_signal(s))
        except (ValueError, OSError):
            pass

    logger.info(
        "Cache refresh worker started. Interval=%ss, limit_invalidated=%s, limit_hot_stale=%s.",
        interval_sec,
        limit_invalidated,
        limit_hot_stale,
    )
    while not shutdown_requested:
        try:
            db = SessionLocal()
            try:
                service = FlightSearchRefreshService(db=db, route_cache=route_cache)
                result = service.refresh_prioritized(
                    limit_invalidated=limit_invalidated,
                    limit_hot_stale=limit_hot_stale,
                )
                if result.get("specs_fetched", 0) or result.get("refreshed", 0):
                    logger.info(
                        "refresh_prioritized specs_fetched=%s refreshed=%s errors=%s",
                        result.get("specs_fetched", 0),
                        result.get("refreshed", 0),
                        result.get("errors", 0),
                    )
            finally:
                db.close()
        except Exception as e:
            logger.exception("Cache refresh cycle failed: %s", e)
        for _ in range(interval_sec):
            if shutdown_requested:
                break
            time.sleep(1)
    logger.info("Cache refresh worker stopped.")


if __name__ == "__main__":
    main()
