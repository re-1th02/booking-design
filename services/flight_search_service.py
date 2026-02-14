"""Flight search service."""
import logging
import time
from sqlalchemy.orm import Session
from typing import Dict, Optional

from repositories.flight_repository import FlightRepository
from utils.errors import CityNotFoundError
from utils.validators import validate_iata_code, validate_date, validate_num_seats

logger = logging.getLogger(__name__)


class FlightSearchService:
    """Service for flight search operations."""

    def __init__(self, db: Session, route_cache: Optional["RedisRouteCache"] = None):
        self.flight_repo = FlightRepository(db)
        if route_cache is not None:
            self._route_cache = route_cache
        else:
            try:
                from config import settings
                from cache.redis_route_cache import RedisRouteCache
                self._route_cache = RedisRouteCache(
                    redis_url=settings.REDIS_URL,
                    ttl_seconds=settings.ROUTE_CACHE_TTL_SECONDS,
                )
            except Exception:
                self._route_cache = None
    
    def search_flights(
        self,
        origin: str,
        destination: str,
        flight_date: str,
        num_seats: int = 1,
        max_hops: int = 3,
        sort_by: str = "cheapest",
    ) -> Dict:
        """
        Search for flights between origin and destination.
        sort_by: 'cheapest' = lowest total price then duration; 'fastest' = lowest journey time then price.
        """
        logger.info("search_flights origin=%s destination=%s date=%s num_seats=%s sort_by=%s", origin, destination, flight_date, num_seats, sort_by)
        # Validate inputs
        if not validate_iata_code(origin):
            logger.warning("Invalid origin code: %s", origin)
            raise ValueError(f"Invalid origin code: {origin}")
        if not validate_iata_code(destination):
            logger.warning("Invalid destination code: %s", destination)
            raise ValueError(f"Invalid destination code: {destination}")
        
        parsed_date = validate_date(flight_date)
        if not parsed_date:
            logger.warning("Invalid date: %s", flight_date)
            raise ValueError(f"Invalid date: {flight_date}. Date must be today or future.")
        
        if not validate_num_seats(num_seats):
            logger.warning("Invalid num_seats: %s", num_seats)
            raise ValueError(f"Invalid num_seats: {num_seats}. Must be between 1 and 9.")
        
        if not (1 <= max_hops <= 4):
            logger.warning("Invalid max_hops: %s", max_hops)
            raise ValueError(f"Invalid max_hops: {max_hops}. Must be between 1 and 4.")
        if sort_by not in ("cheapest", "fastest"):
            logger.warning("Invalid sort_by: %s", sort_by)
            raise ValueError(f"Invalid sort_by: {sort_by}. Use 'cheapest' or 'fastest'.")

        # Validate cities exist
        origin_code = origin.upper()
        dest_code = destination.upper()
        if not self.flight_repo.get_city_by_code(origin_code):
            logger.warning("Origin city not found: %s", origin)
            raise CityNotFoundError(origin)
        if not self.flight_repo.get_city_by_code(dest_code):
            logger.warning("Destination city not found: %s", destination)
            raise CityNotFoundError(destination)

        start_time = time.time()
        routes = None
        if self._route_cache and self._route_cache.is_available:
            routes = self._route_cache.get_route_search(
                origin_code=origin_code,
                dest_code=dest_code,
                flight_date=parsed_date,
                num_seats=num_seats,
                max_hops=max_hops,
                sort_by=sort_by,
            )
            if routes is not None:
                search_time_ms = int((time.time() - start_time) * 1000)
                logger.info("search_flights cache hit origin=%s dest=%s date=%s sort_by=%s", origin_code, dest_code, flight_date, sort_by)
                return {
                    "routes": routes,
                    "total_routes": len(routes),
                    "search_time_ms": search_time_ms,
                    "max_hops_searched": max_hops,
                    "sort_by": sort_by,
                }
        routes = self.flight_repo.search_routes(
            origin_code=origin_code,
            dest_code=dest_code,
            flight_date=parsed_date,
            num_seats=num_seats,
            max_hops=max_hops,
            sort_by=sort_by,
        )
        if self._route_cache and self._route_cache.is_available:
            self._route_cache.set_route_search(
                origin_code=origin_code,
                dest_code=dest_code,
                flight_date=parsed_date,
                num_seats=num_seats,
                max_hops=max_hops,
                sort_by=sort_by,
                routes=routes,
            )
        search_time_ms = int((time.time() - start_time) * 1000)
        logger.info("search_flights found %s routes in %s ms", len(routes), search_time_ms)
        
        return {
            "routes": routes,
            "total_routes": len(routes),
            "search_time_ms": search_time_ms,
            "max_hops_searched": max_hops,
            "sort_by": sort_by,
        }
