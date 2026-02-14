"""Models package. Import all models so SQLAlchemy can resolve relationships (e.g. Booking -> User)."""
from models.base import BaseModel
from models.city import City
from models.user import User
from models.flight import Flight
from models.flight_instance import FlightInstance
from models.booking import Booking
from models.booking_segment import BookingSegment
from models.payment import Payment

__all__ = [
    "BaseModel",
    "City",
    "User",
    "Flight",
    "FlightInstance",
    "Booking",
    "BookingSegment",
    "Payment",
]
