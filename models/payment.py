"""Payment model."""
from sqlalchemy import Column, String, Numeric, ForeignKey, Index, text, Enum
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from database.connection import Base
from models.base import BaseModel
from primitives.status import PaymentStatus


class Payment(Base, BaseModel):
    """Payment model."""
    __tablename__ = "payments"
    
    booking_id = Column(UUID(as_uuid=True), ForeignKey("bookings.id"), nullable=False, unique=True, index=True)
    amount = Column(Numeric(10, 2), nullable=False)
    payment_method = Column(String(50), nullable=False)  # CREDIT_CARD, DEBIT_CARD, UPI, etc.
    payment_reference = Column(String(100), index=True)  # External payment gateway ID
    payment_details = Column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    status = Column(
        Enum(PaymentStatus, values_callable=lambda x: [e.value for e in x], native_enum=False),
        nullable=False,
        default=PaymentStatus.PENDING,
        index=True,
    )
    transaction_id = Column(String(100))
    
    # Relationships
    booking = relationship("Booking", back_populates="payment")
    
    __table_args__ = (
        Index('idx_payment_booking', 'booking_id'),
        Index('idx_payment_status', 'status'),
        Index('idx_payment_reference', 'payment_reference'),
    )
