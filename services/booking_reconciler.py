"""
Expiry processor: process Redis expiry windows (10s buckets), mark expired PENDING
bookings as FAILED and recalculate seats. Processes a range of windows so no block is missed.
"""
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional, Tuple

from sqlalchemy.orm import Session

from primitives.status import BookingStatus
from repositories.booking_repository import BookingRepository
from repositories.flight_repository import FlightRepository

logger = logging.getLogger(__name__)


def _get_expiry_windows() -> Optional[Any]:
    """Lazy-load Redis expiry windows client. Returns None if Redis unavailable."""
    try:
        from config import settings
        from cache.redis_expiry_windows import RedisExpiryWindows
        return RedisExpiryWindows(redis_url=settings.REDIS_URL)
    except Exception as e:
        logger.debug("Redis expiry windows not available: %s", e)
        return None


def _parse_window_entry(entry: str) -> Optional[Tuple[uuid.UUID, bool]]:
    """
    Parse a window list entry: plain UUID or 'failed:<uuid>'.
    Returns (booking_id, from_failed_window) or None if invalid.
    """
    from_failed = entry.startswith("failed:")
    raw = entry.split(":", 1)[1] if from_failed else entry
    try:
        return (uuid.UUID(raw), from_failed)
    except ValueError:
        return None


class BookingReconciler:
    """
    Processes expiry windows: for each window, load bookings; if PENDING and expired
    (or from failed window), recalc seats and set booking to FAILED.
    """

    def __init__(self, db: Session, expiry_windows: Optional[Any] = None):
        self.db = db
        self.booking_repo = BookingRepository(db)
        self.flight_repo = FlightRepository(db)
        self.expiry_windows = expiry_windows if expiry_windows is not None else _get_expiry_windows()

    def _process_booking_ids(
        self,
        booking_ids: list,
        window_id: int,
        now: datetime,
        result: dict,
    ) -> None:
        """Process one window's booking IDs; update result counters in place."""
        for entry in booking_ids:
            parsed = _parse_window_entry(entry)
            if not parsed:
                result["errors"] += 1
                logger.warning("expiry_processor invalid booking_id=%s", entry)
                continue
            booking_id, from_failed_window = parsed

            booking = self.booking_repo.get_booking_by_id(booking_id)
            if not booking:
                result["skipped"] += 1
                logger.debug("expiry_processor booking not found id=%s", entry)
                continue

            status = getattr(booking.status, "value", booking.status)
            if status != BookingStatus.PENDING.value and not from_failed_window:
                result["skipped"] += 1
                continue
            if not from_failed_window:
                if booking.expires_at is None:
                    result["skipped"] += 1
                    continue
                expires_utc = booking.expires_at.replace(tzinfo=timezone.utc) if booking.expires_at.tzinfo is None else booking.expires_at
                if expires_utc > now:
                    result["skipped"] += 1
                    continue

            try:
                instance_ids = {seg.flight_instance_id for seg in booking.segments}
                for instance_id in instance_ids:
                    self.flight_repo.lock_and_recalculate_seats(instance_id)
                self.booking_repo.update_booking_status(booking_id, BookingStatus.FAILED)
                result["processed"] += 1
                logger.info(
                    "expiry_processor failed booking_id=%s window_id=%s instances=%s",
                    booking_id, window_id, len(instance_ids),
                )
            except Exception as e:
                result["errors"] += 1
                logger.exception("expiry_processor error booking_id=%s: %s", booking_id, e)

    def run_once(self) -> dict:
        """
        Fetch all expired windows in range [latest - LOOKBACK_WINDOWS, latest],
        process each window's bookings: if PENDING and expired, recalc seats and set FAILED.
        Returns {"processed": int, "skipped": int, "errors": int, "windows_processed": int}.
        """
        result = {"processed": 0, "skipped": 0, "errors": 0, "windows_processed": 0}
        if not self.expiry_windows or not self.expiry_windows.is_available():
            return result

        latest, oldest = self.expiry_windows.get_expired_window_id_range()
        now = datetime.now(timezone.utc)

        # Process from latest down to oldest so we never miss a block (catch-up after slow run)
        for window_id in range(latest, oldest - 1, -1):
            booking_ids = self.expiry_windows.fetch_and_clear_window(window_id)
            if not booking_ids:
                continue
            logger.info("expiry_processor processing window_id=%s booking_ids=%s", window_id, len(booking_ids))
            result["windows_processed"] += 1
            self._process_booking_ids(booking_ids, window_id, now, result)

        return result
