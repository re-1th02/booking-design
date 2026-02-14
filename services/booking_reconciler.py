"""
Process Redis expiry windows every 10 seconds: fetch all expired windows in range
(latest minus lookback), update booking status to FAILED and recalculate seats.
Processes a range of windows so no block is missed if one run takes longer than 10s.
"""
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from primitives.status import BookingStatus
from repositories.booking_repository import BookingRepository
from repositories.flight_repository import FlightRepository

logger = logging.getLogger(__name__)


def _get_expiry_windows():
    try:
        from cache.redis_expiry_windows import RedisExpiryWindows
        from config import settings
        return RedisExpiryWindows(redis_url=settings.REDIS_URL)
    except Exception as e:
        logger.debug("Redis expiry windows not available: %s", e)
        return None


class BookingReconciler:
    """
    Every 10s: fetch all expired windows in [latest - LOOKBACK_WINDOWS, latest],
    process each booking: if PENDING and expired, recalculate seats and set FAILED.
    Processing a range avoids missing blocks when one run takes longer than 10s.
    """

    def __init__(self, db: Session, expiry_windows: Optional[Any] = None):
        self.db = db
        self.booking_repo = BookingRepository(db)
        self.flight_repo = FlightRepository(db)
        self.expiry_windows = expiry_windows if expiry_windows is not None else _get_expiry_windows()

    def _process_booking_ids(self, booking_ids: list, window_id: int, now: datetime, result: dict) -> None:
        """Process a list of booking IDs for one window; update result in place."""
        for booking_id_str in booking_ids:
            IS_FAILED = False
            try:
                if booking_id_str.startswith('failed:'):
                    booking_id_str = booking_id_str.split(':')[1]
                    IS_FAILED = True
                booking_id = uuid.UUID(booking_id_str)
            except ValueError:
                result["errors"] += 1
                logger.warning("expiry_processor invalid booking_id=%s", booking_id_str)
                continue

            booking = self.booking_repo.get_booking_by_id(booking_id)
            if not booking:
                result["skipped"] += 1
                logger.debug("expiry_processor booking not found id=%s", booking_id_str)
                continue

            status = getattr(booking.status, "value", booking.status)
            if status != BookingStatus.PENDING.value and not IS_FAILED:
                result["skipped"] += 1
                continue

            expires_at = booking.expires_at
            if expires_at is None and not IS_FAILED:
                result["skipped"] += 1
                continue
            expires_at_utc = expires_at.replace(tzinfo=timezone.utc) if expires_at.tzinfo is None else expires_at
            if expires_at_utc > now and not IS_FAILED:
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
                    booking_id_str,
                    window_id,
                    len(instance_ids),
                )
            except Exception as e:
                result["errors"] += 1
                logger.exception("expiry_processor error booking_id=%s: %s", booking_id_str, e)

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
