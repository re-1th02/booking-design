"""Payment service."""
import logging
from sqlalchemy.orm import Session
from typing import Optional
from repositories.payment_repository import PaymentRepository
from repositories.booking_repository import BookingRepository
from primitives.status import BookingStatus, PaymentStatus
from utils.errors import BookingNotFoundError

logger = logging.getLogger(__name__)


class PaymentService:
    """Service for payment operations."""
    
    def __init__(self, db: Session):
        self.payment_repo = PaymentRepository(db)
        self.booking_repo = BookingRepository(db)
        self.db = db
    
    def process_payment_webhook(
        self,
        payment_reference: str,
        status: str,
        transaction_id: Optional[str] = None
    ) -> bool:
        """
        Process payment webhook from payment gateway.
        Idempotent operation.
        """
        logger.info("process_payment_webhook ref=%s status=%s", payment_reference, status)
        # Check if payment already processed
        payment = self.payment_repo.get_payment_by_reference(payment_reference)
        if not payment:
            logger.warning("process_payment_webhook payment not found: %s", payment_reference)
            return False
        
        # Normalize gateway status to our enum (e.g. "SUCCESS" -> CONFIRMED)
        status_value = status.upper() if isinstance(status, str) else status
        if status_value == "SUCCESS":
            status_value = PaymentStatus.CONFIRMED.value
        success = self.payment_repo.update_payment_status(
            payment_id=payment.id,
            status=status_value,
            transaction_id=transaction_id
        )
        
        logger.info("Payment status updated: %s", success)
        if success and status_value == PaymentStatus.CONFIRMED.value:
            # Update booking status to CONFIRMED
            self.booking_repo.update_booking_status(
                booking_id=payment.booking_id,
                status=BookingStatus.CONFIRMED
            )
        elif success and status_value == PaymentStatus.FAILED.value:
            # Update booking status to FAILED
            self.booking_repo.update_booking_status(
                booking_id=payment.booking_id,
                status=BookingStatus.FAILED
            )
            try:
                logger.info("Adding booking to failed window: %s", str(payment.booking_id))
                from cache.redis_expiry_windows import RedisExpiryWindows
                from config import settings
                store = RedisExpiryWindows(redis_url=settings.REDIS_URL)
                logger.info("Redis expiry windows available: %s", store.is_available())
                if store.is_available():
                    store.add_booking_to_failed_window(str(payment.booking_id))
            except Exception as e:
                logger.warning("Could not add booking to failed window: %s", e)
        
        logger.info("process_payment_webhook ref=%s success=%s booking_id=%s", payment_reference, success, str(payment.booking_id) if payment else None)
        return success
