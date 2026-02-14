"""FlightInstance model."""
from sqlalchemy import Column, String, Integer, Date, DateTime, Numeric, ForeignKey, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from database.connection import Base
from models.base import BaseModel


class FlightInstance(Base, BaseModel):
    """Flight instance on a specific date."""
    __tablename__ = "flight_instances"
    
    flight_id = Column(UUID(as_uuid=True), ForeignKey("flights.id"), nullable=False, index=True)
    flight_date = Column(Date, nullable=False, index=True)
    departure_time = Column(DateTime(timezone=True), nullable=False, index=True)
    arrival_time = Column(DateTime(timezone=True), nullable=False, index=True)
    seats_available = Column(Integer, nullable=False, index=True)
    seats_total = Column(Integer, nullable=False)
    base_price_per_seat = Column(Numeric(10, 2), nullable=False)
    status = Column(String(20), nullable=False, default="ACTIVE")  # ACTIVE, CANCELLED, DELAYED
    
    # Relationships
    flight = relationship("Flight", back_populates="instances")
    booking_segments = relationship("BookingSegment", back_populates="flight_instance")
    
    __table_args__ = (
        Index('idx_flight_instance_date', 'flight_date'),
        Index('idx_flight_instance_time', 'departure_time', 'arrival_time'),
        Index('idx_flight_instance_active', 'status'),
        Index('idx_flight_instance_seats', 'seats_available'),
    )
