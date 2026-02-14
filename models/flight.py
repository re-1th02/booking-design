"""Flight model."""
from sqlalchemy import Column, String, Integer, Time, Numeric, ForeignKey, Index, Date
from sqlalchemy.orm import relationship
from database.connection import Base
from models.base import BaseModel


class Flight(Base, BaseModel):
    """Flight schedule/template model."""
    __tablename__ = "flights"
    
    flight_number = Column(String(10), nullable=False, index=True)
    origin_city_code = Column(String(3), ForeignKey("cities.code"), nullable=False)
    dest_city_code = Column(String(3), ForeignKey("cities.code"), nullable=False)
    scheduled_departure_time = Column(Time, nullable=False)
    scheduled_arrival_time = Column(Time, nullable=False)
    duration_minutes = Column(Integer, nullable=False)
    total_seats = Column(Integer, nullable=False)
    cost_per_seat = Column(Numeric(10, 2), nullable=False)
    
    # Relationships (City primary key is id; we reference cities.code)
    origin_city = relationship("City", foreign_keys=[origin_city_code], primaryjoin="Flight.origin_city_code == City.code")
    dest_city = relationship("City", foreign_keys=[dest_city_code], primaryjoin="Flight.dest_city_code == City.code")
    instances = relationship("FlightInstance", back_populates="flight")
    
    __table_args__ = (
        Index('idx_flight_number', 'flight_number'),
    )
