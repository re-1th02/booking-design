"""
Redis time-window structure for booking expiry: 10-second blocks over the 15-minute expiry range.

- On booking create: add booking_id to the window key for expires_at (window_id = ts // 10).
- Every 10s a worker fetches the latest expired window, processes each booking (update status, recalc seats), then clears the window.

Key: expiry_window:{window_id}  where window_id = int(expires_at.timestamp()) // 10
Value: list of booking IDs (RPUSH). 15 min = 900s => 90 windows of 10s.
"""
import logging
from datetime import datetime, timezone
from typing import Any, List, Optional

logger = logging.getLogger(__name__)

EXPIRY_WINDOW_PREFIX = "expiry_window"
FAILED_WINDOW_PREFIX = "failed_window"
WINDOW_SECONDS = 10
BOOKING_EXPIRY_SECONDS = 15 * 60  # 15 min
# Max windows to look back when catching up (avoids missing blocks if processing is slow)
LOOKBACK_WINDOWS = 90  # 90 * 10s = 15 min


def window_id_from_timestamp(ts: float) -> int:
    """Convert timestamp to window id (10s block)."""
    return int(ts) // WINDOW_SECONDS


def window_id_from_datetime(dt: datetime) -> int:
    """Convert datetime to window id. Uses UTC if naive."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return window_id_from_timestamp(dt.timestamp())


class RedisExpiryWindows:
    """
    Store booking IDs in 10s expiry windows. Worker processes the latest expired window every 10s.
    Uses lazy connection: connects on first use and retries if Redis was unavailable at init.
    """

    def __init__(self, redis_client: Optional[Any] = None, redis_url: Optional[str] = None):
        self._redis = redis_client
        self._redis_url = redis_url
        if redis_client is None and redis_url:
            self._ensure_connection()

    def _ensure_connection(self) -> None:
        """Try to connect to Redis if we have a URL and no client (e.g. retry after init failure)."""
        if self._redis is not None or not self._redis_url:
            return
        try:
            import redis
            self._redis = redis.from_url(self._redis_url, decode_responses=True)
            self._redis.ping()
        except Exception as e:
            logger.debug("Redis expiry windows connect %s: %s", self._redis_url, e)
            self._redis = None

    def is_available(self) -> bool:
        self._ensure_connection()
        if self._redis is None:
            return False
        try:
            self._redis.ping()
            return True
        except Exception:
            self._redis = None
            return False

    def add_booking_to_window(self, booking_id: str, expires_at: datetime) -> None:
        """
        Add a booking to the 10s window that contains its expiry time.
        Called when the booking is created (expires_at = now + 15 min).
        """
        self._ensure_connection()
        logger.info("add_booking_to_window connection established: %s", self._redis is not None)
        if not self._redis:
            return
        try:
            wid = window_id_from_datetime(expires_at)
            key = f"{EXPIRY_WINDOW_PREFIX}:{wid}"
            self._redis.rpush(key, booking_id)
            logger.info("add_booking_to_window booking_id=%s window_id=%s", booking_id, wid)
        except Exception as e:
            logger.warning("add_booking_to_window failed for %s: %s", booking_id, e)
    
    def add_booking_to_failed_window(self, booking_id: str) -> None:
        """
        Add a booking to the failed window (current 10s window).
        """
        self._ensure_connection()
        logger.info("add_booking_to_failed_window connection established: %s", self._redis is not None)
        if not self._redis:
            return
        try:
            key = f"{EXPIRY_WINDOW_PREFIX}:{window_id_from_datetime(datetime.now(timezone.utc))}"
            self._redis.rpush(key, f'failed:{booking_id}')
            logger.info("add_booking_to_failed_window booking_id=%s, key=%s", booking_id, key)
        except Exception as e:
            logger.warning("add_booking_to_failed_window failed for %s: %s", booking_id, e)

    def get_latest_expired_window_id(self) -> int:
        """The 10s block that has just fully expired (now - 10s, rounded down)."""
        now_ts = datetime.now(timezone.utc).timestamp()
        return window_id_from_timestamp(now_ts - WINDOW_SECONDS)

    def get_expired_window_id_range(self) -> tuple:
        """
        (latest_window_id, oldest_window_id) to process so no block is missed.
        Latest = just-expired 10s block; oldest = latest - LOOKBACK_WINDOWS.
        """
        latest = self.get_latest_expired_window_id()
        oldest = latest - LOOKBACK_WINDOWS
        return (latest, oldest)

    def fetch_and_clear_window(self, window_id: int) -> List[str]:
        """
        Return all booking IDs in the given window and delete the key (so we don't reprocess).
        Returns list of booking_id strings.
        """
        self._ensure_connection()
        if not self._redis:
            return []
        key = f"{EXPIRY_WINDOW_PREFIX}:{window_id}"
        try:
            booking_ids = self._redis.lrange(key, 0, -1) or []
            if booking_ids:
                self._redis.delete(key)
            
            return list(booking_ids)
        except Exception as e:
            logger.warning("fetch_and_clear_window failed for window_id=%s: %s", window_id, e)
            return []
