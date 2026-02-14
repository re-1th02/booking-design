"""Custom exceptions."""
from fastapi import HTTPException, status


class FlightBookingException(HTTPException):
    """Base exception for flight booking system."""
    pass


class CityNotFoundError(FlightBookingException):
    """City not found."""
    def __init__(self, city_code: str):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"City '{city_code}' not found"
        )


class FlightNotFoundError(FlightBookingException):
    """Flight not found."""
    def __init__(self, message: str = "Flight not found"):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=message
        )


class InsufficientSeatsError(FlightBookingException):
    """Insufficient seats available."""
    def __init__(self, message: str = "Seats no longer available"):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail=message
        )


class BookingNotFoundError(FlightBookingException):
    """Booking not found."""
    def __init__(self, booking_reference: str):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Booking '{booking_reference}' not found"
        )


class BookingExpiredError(FlightBookingException):
    """Booking expired."""
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Booking has expired"
        )


class UnauthorizedError(FlightBookingException):
    """Unauthorized access."""
    def __init__(self, message: str = "Unauthorized"):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=message
        )


class ForbiddenError(FlightBookingException):
    """Forbidden access."""
    def __init__(self, message: str = "Access denied"):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=message
        )


class InvalidRouteError(FlightBookingException):
    """Invalid route."""
    def __init__(self, message: str = "Route not found or expired"):
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=message
        )
