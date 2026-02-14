"""Flight controller: search."""
import logging
from sqlalchemy.orm import Session
from services.flight_search_service import FlightSearchService

logger = logging.getLogger(__name__)


class FlightController:
    """Handles flight search operations."""

    def __init__(self, db: Session):
        self.db = db
        self.search_service = FlightSearchService(db)

    def search(
        self,
        origin: str,
        destination: str,
        date: str,
        num_seats: int = 1,
        max_hops: int = 3,
        sort_by: str = "cheapest",
    ) -> dict:
        """Search flights. Returns dict with routes, total_routes, search_time_ms, max_hops_searched."""
        logger.info("search origin=%s destination=%s date=%s sort_by=%s", origin, destination, date, sort_by)
        return self.search_service.search_flights(
            origin=origin,
            destination=destination,
            flight_date=date,
            num_seats=num_seats,
            max_hops=max_hops,
            sort_by=sort_by,
        )
