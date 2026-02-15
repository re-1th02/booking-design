"""Payment service: process webhooks from PSP and sync payment/booking status."""
import logging
from typing import Optional

from sqlalchemy.orm import Session

from primitives.status import BookingStatus, PaymentStatus
from repositories.booking_repository import BookingRepository
from repositories.payment_repository import PaymentRepository

logger = logging.getLogger(__name__)


def _normalize_webhook_status(status: str) -> str:
    """Map gateway status to our enum value (e.g. SUCCESS -> CONFIRMED)."""
    value = status.upper() if isinstance(status, str) else status
    if value == "SUCCESS":
        return PaymentStatus.CONFIRMED.value
    return value


def _add_booking_to_failed_window(booking_id) -> None:
    """Record booking in Redis failed window for visibility. Swallows errors."""
    try:
        from config import settings
        from cache.redis_expiry_windows import RedisExpiryWindows
        store = RedisExpiryWindows(redis_url=settings.REDIS_URL)
        if store.is_available():
            store.add_booking_to_failed_window(str(booking_id))
    except Exception as e:
        logger.warning("Could not add booking to failed window: %s", e)


class PaymentService:
    """Process payment webhooks (idempotent) and sync booking status; optional Redis failed window."""

    def __init__(self, db: Session):
        self.db = db
        self.payment_repo = PaymentRepository(db)
        self.booking_repo = BookingRepository(db)

    def process_payment_webhook(
        self,
        payment_reference: str,
        status: str,
        transaction_id: Optional[str] = None,
    ) -> bool:
        """
        Process webhook from payment gateway. Idempotent.
        Updates payment status and booking (CONFIRMED/FAILED); on FAILED, optionally adds to Redis.
        """
        logger.info("process_payment_webhook ref=%s status=%s", payment_reference, status)
        payment = self.payment_repo.get_payment_by_reference(payment_reference)
        if not payment:
            logger.warning("process_payment_webhook payment not found: %s", payment_reference)
            return False

        status_value = _normalize_webhook_status(status)
        success = self.payment_repo.update_payment_status(
            payment_id=payment.id,
            status=status_value,
            transaction_id=transaction_id,
        )
        if not success:
            return success

        if status_value == PaymentStatus.CONFIRMED.value:
            self.booking_repo.update_booking_status(
                booking_id=payment.booking_id,
                status=BookingStatus.CONFIRMED,
            )
        elif status_value == PaymentStatus.FAILED.value:
            self.booking_repo.update_booking_status(
                booking_id=payment.booking_id,
                status=BookingStatus.FAILED,
            )
            _add_booking_to_failed_window(payment.booking_id)

        logger.info(
            "process_payment_webhook ref=%s success=%s booking_id=%s",
            payment_reference, success, payment.booking_id,
        )
        return success
