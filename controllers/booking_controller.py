"""Booking controller: create, fetch."""
import logging
from sqlalchemy.orm import Session
from uuid import UUID
from repositories.flight_repository import FlightRepository
from services.booking_service import BookingService

logger = logging.getLogger(__name__)


class BookingController:
    """Handles booking operations."""

    def __init__(self, db: Session):
        self.db = db
        self.flight_repo = FlightRepository(db)
        self.booking_service = BookingService(db)

    def create_booking(
        self,
        user_id: UUID,
        route_id: str,
        num_seats: int,
        passenger_details: list[dict],
        payment_method: str,
    ) -> dict:
        """Create booking. Reconstructs route from route_id (uuid or uuid_uuid). Returns booking payload."""
        logger.info("create_booking user_id=%s route_id=%s num_seats=%s", user_id, route_id, num_seats)
        route_parts = route_id.split("_")
        flight_instance_ids = [UUID(part) for part in route_parts]
        segments_data = []
        total_price = 0.0
        for instance_id in flight_instance_ids:
            instance = self.flight_repo.get_flight_instance(instance_id)
            if not instance:
                logger.warning("create_booking flight instance not found: %s", instance_id)
                raise ValueError(f"Flight instance {instance_id} not found")
            flight = instance.flight
            segments_data.append({
                "flight_instance_id": str(instance.id),
                "flight_id": str(instance.flight_id),
                "flight_number": flight.flight_number,
                "origin_city_code": flight.origin_city_code,
                "dest_city_code": flight.dest_city_code,
                "departure_time": instance.departure_time,
                "arrival_time": instance.arrival_time,
                "price_per_seat": float(instance.base_price_per_seat),
                "seats_available": instance.seats_available,
            })
            total_price += float(instance.base_price_per_seat) * num_seats
        route_data = {"segments": segments_data, "total_price": total_price, "num_segments": len(segments_data)}
        return self.booking_service.create_booking(
            user_id=user_id,
            route_data=route_data,
            num_seats=num_seats,
            passenger_details=passenger_details,
            payment_method=payment_method,
        )

    def fetch_booking(self, booking_reference: str, user_id: UUID) -> dict:
        """Fetch booking by reference for the given user."""
        logger.info("fetch_booking ref=%s user_id=%s", booking_reference, user_id)
        return self.booking_service.fetch_booking(booking_reference=booking_reference, user_id=user_id)
