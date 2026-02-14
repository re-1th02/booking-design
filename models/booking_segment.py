"""BookingSegment model."""
from sqlalchemy import Column, Integer, Numeric, ForeignKey, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from database.connection import Base
from models.base import BaseModel


class BookingSegment(Base, BaseModel):
    """Booking segment (one leg of multi-leg journey)."""
    __tablename__ = "booking_segments"
    
    booking_id = Column(UUID(as_uuid=True), ForeignKey("bookings.id"), nullable=False, index=True)
    flight_instance_id = Column(UUID(as_uuid=True), ForeignKey("flight_instances.id"), nullable=False, index=True)
    segment_order = Column(Integer, nullable=False)
    num_seats = Column(Integer, nullable=False)
    price_per_seat = Column(Numeric(10, 2), nullable=False)
    subtotal = Column(Numeric(10, 2), nullable=False)
    
    # Relationships
    booking = relationship("Booking", back_populates="segments")
    flight_instance = relationship("FlightInstance", back_populates="booking_segments")
    
    __table_args__ = (
        Index('idx_booking_segment_booking', 'booking_id', 'segment_order'),
        Index('idx_booking_segment_flight', 'flight_instance_id'),
    )
