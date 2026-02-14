"""Booking model."""
from sqlalchemy import Column, String, Integer, DateTime, Numeric, ForeignKey, Index, text, Enum
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from database.connection import Base
from models.base import BaseModel
from primitives.status import BookingStatus


class Booking(Base, BaseModel):
    """Booking model."""
    __tablename__ = "bookings"
    
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    booking_reference = Column(String(20), unique=True, nullable=False, index=True)
    status = Column(
        Enum(BookingStatus, values_callable=lambda x: [e.value for e in x], native_enum=False),
        nullable=False,
        default=BookingStatus.PENDING,
        index=True,
    )
    total_amount = Column(Numeric(10, 2), nullable=False)
    booking_details = Column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    num_seats = Column(Integer, nullable=False)
    expires_at = Column(DateTime(timezone=True))
    
    # Relationships
    user = relationship("User", back_populates="bookings")
    segments = relationship("BookingSegment", back_populates="booking", order_by="BookingSegment.segment_order")
    payment = relationship("Payment", back_populates="booking", uselist=False)
    
    __table_args__ = (
        Index('idx_booking_user', 'user_id', 'created_at'),
        Index('idx_booking_reference', 'booking_reference'),
        Index('idx_booking_status', 'status'),
    )
