"""Booking routes. Delegate to BookingController."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from database.connection import get_db
from api.dependencies import get_current_user
from controllers.booking_controller import BookingController
from schemas.booking_schemas import BookingRequest, BookingResponse, FetchBookingResponse
from utils.errors import InvalidRouteError, InsufficientSeatsError, BookingNotFoundError, BookingExpiredError, ForbiddenError
from models.user import User

router = APIRouter(prefix="/api/v1/bookings", tags=["bookings"])


@router.post("", response_model=BookingResponse)
def create_booking(
    request: BookingRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a new booking (requires JWT)."""
    try:
        controller = BookingController(db)
        result = controller.create_booking(
            user_id=current_user.id,
            route_id=request.route_id,
            num_seats=request.num_seats,
            passenger_details=[p.model_dump() for p in request.passenger_details],
            payment_method=request.payment_method,
        )
        return BookingResponse(success=True, data=result)
    except (InvalidRouteError, InsufficientSeatsError) as e:
        raise HTTPException(status_code=e.status_code, detail=str(e.detail))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(e)}",
        )


@router.get("/{booking_reference}", response_model=FetchBookingResponse)
def fetch_booking(
    booking_reference: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Fetch booking by reference (requires JWT)."""
    try:
        controller = BookingController(db)
        result = controller.fetch_booking(
            booking_reference=booking_reference,
            user_id=current_user.id,
        )
        return FetchBookingResponse(success=True, data=result)
    except (BookingNotFoundError, BookingExpiredError, ForbiddenError) as e:
        raise HTTPException(status_code=e.status_code, detail=str(e.detail))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(e)}",
        )
