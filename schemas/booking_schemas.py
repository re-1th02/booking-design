"""Booking-related schemas."""
from pydantic import BaseModel, Field
from typing import List, Optional
from datetime import datetime


class PassengerDetail(BaseModel):
    """Passenger detail."""
    name: str
    age: int = Field(..., ge=0, le=150)
    id_type: str
    id_number: str


class BookingRequest(BaseModel):
    """Booking request."""
    route_id: str = Field(..., description="Route ID from search response")
    num_seats: int = Field(..., ge=1, le=9)
    passenger_details: List[PassengerDetail]
    payment_method: str = Field(..., description="Payment method: CREDIT_CARD, DEBIT_CARD, UPI")


class BookingSegmentResponse(BaseModel):
    """Booking segment response."""
    flight_number: str
    origin: str
    destination: str
    departure_time: str
    arrival_time: str


class PaymentInfo(BaseModel):
    """Payment information."""
    payment_id: str
    status: str
    payment_url: Optional[str] = None


class BookingResponse(BaseModel):
    """Booking response."""
    success: bool = True
    data: dict


class FetchBookingResponse(BaseModel):
    """Fetch booking response."""
    success: bool = True
    data: dict
