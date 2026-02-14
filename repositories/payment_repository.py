"""Payment repository."""
from sqlalchemy.orm import Session
from typing import Optional, Dict, Any, List
from datetime import datetime
import uuid

from models.payment import Payment
from primitives.status import PaymentStatus


class PaymentRepository:
    """Repository for payment-related database operations."""
    
    def __init__(self, db: Session):
        self.db = db
    
    def create_payment(
        self,
        booking_id: uuid.UUID,
        amount: float,
        payment_method: str,
        payment_reference: Optional[str] = None,
        payment_details: Optional[Dict[str, Any]] = None,
    ) -> Payment:
        """Create payment record."""
        details = payment_details if payment_details is not None else {}
        payment = Payment(
            booking_id=booking_id,
            amount=amount,
            payment_method=payment_method,
            payment_reference=payment_reference,
            payment_details=details,
            status=PaymentStatus.PENDING
        )
        
        self.db.add(payment)
        self.db.commit()
        self.db.refresh(payment)
        return payment
    
    def get_payment_by_booking_id(
        self,
        booking_id: uuid.UUID
    ) -> Optional[Payment]:
        """Get payment by booking ID."""
        return self.db.query(Payment).filter(
            Payment.booking_id == booking_id
        ).first()
    
    def update_payment_status(
        self,
        payment_id: uuid.UUID,
        status: str,
        transaction_id: Optional[str] = None
    ) -> bool:
        """Update payment status."""
        payment = self.db.query(Payment).filter(Payment.id == payment_id).first()
        if not payment:
            return False
        
        payment.status = status if isinstance(status, PaymentStatus) else PaymentStatus(status)
        if transaction_id:
            payment.transaction_id = transaction_id
        payment.updated_at = datetime.utcnow()
        self.db.commit()
        return True
    
    def get_payment_by_reference(
        self,
        payment_reference: str
    ) -> Optional[Payment]:
        """Get payment by external reference (idempotency check)."""
        return self.db.query(Payment).filter(
            Payment.payment_reference == payment_reference
        ).first()

    def get_payment_by_id(self, payment_id: uuid.UUID) -> Optional[Payment]:
        """Get payment by primary key."""
        return self.db.query(Payment).filter(Payment.id == payment_id).first()

    def get_pending_payments(self, limit: Optional[int] = None) -> List[Payment]:
        """Fetch payments with status PENDING for checker/sync."""
        query = self.db.query(Payment).filter(Payment.status == PaymentStatus.PENDING)
        if limit is not None:
            query = query.limit(limit)
        return query.all()
