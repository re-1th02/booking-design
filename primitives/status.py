"""Status enums for booking and payment."""
from enum import Enum


class BookingStatus(str, Enum):
    """Booking lifecycle status."""

    PENDING = "PENDING"
    FAILED = "FAILED"
    CANCELED = "CANCELED"
    CONFIRMED = "CONFIRMED"


class PaymentStatus(str, Enum):
    """Payment lifecycle status."""

    PENDING = "PENDING"
    FAILED = "FAILED"
    CANCELED = "CANCELED"
    CONFIRMED = "CONFIRMED"
