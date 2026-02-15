"""Flight search service: validate params, optional Redis cache, then DB search."""
import logging
import time
from datetime import date
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from repositories.flight_repository import FlightRepository
from utils.errors import CityNotFoundError
from utils.validators import validate_date, validate_iata_code, validate_num_seats

logger = logging.getLogger(__name__)


def _validate_search_params(
    origin: str,
    destination: str,
    flight_date: str,
    num_seats: int,
    max_hops: int,
    sort_by: str,
) -> tuple[str, str, date]:
    """Validate and normalize search params. Returns (origin_code, dest_code, parsed_date)."""
    if not validate_iata_code(origin):
        raise ValueError(f"Invalid origin code: {origin}")
    if not validate_iata_code(destination):
        raise ValueError(f"Invalid destination code: {destination}")
    parsed_date = validate_date(flight_date)
    if not parsed_date:
        raise ValueError(f"Invalid date: {flight_date}. Date must be today or future.")
    if not validate_num_seats(num_seats):
        raise ValueError(f"Invalid num_seats: {num_seats}. Must be between 1 and 9.")
    if not 1 <= max_hops <= 4:
        raise ValueError(f"Invalid max_hops: {max_hops}. Must be between 1 and 4.")
    if sort_by not in ("cheapest", "fastest"):
        raise ValueError(f"Invalid sort_by: {sort_by}. Use 'cheapest' or 'fastest'.")
    return origin.upper(), destination.upper(), parsed_date


def _build_search_response(
    routes: List, search_time_ms: int, max_hops: int, sort_by: str
) -> Dict:
    """Build unified search result dict."""
    return {
        "routes": routes,
        "total_routes": len(routes),
        "search_time_ms": search_time_ms,
        "max_hops_searched": max_hops,
        "sort_by": sort_by,
    }


class FlightSearchService:
    """Search flights (direct + multi-hop). Uses optional Redis route cache then DB."""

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
        Search flights between origin and destination.
        sort_by: 'cheapest' = by price then duration; 'fastest' = by duration then price.
        """
        logger.info(
            "search_flights origin=%s destination=%s date=%s num_seats=%s sort_by=%s",
            origin, destination, flight_date, num_seats, sort_by,
        )
        origin_code, dest_code, parsed_date = _validate_search_params(
            origin, destination, flight_date, num_seats, max_hops, sort_by,
        )
        if not self.flight_repo.get_city_by_code(origin_code):
            raise CityNotFoundError(origin)
        if not self.flight_repo.get_city_by_code(dest_code):
            raise CityNotFoundError(destination)

        start = time.time()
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
                search_time_ms = int((time.time() - start) * 1000)
                logger.info("search_flights cache hit origin=%s dest=%s date=%s", origin_code, dest_code, flight_date)
                return _build_search_response(routes, search_time_ms, max_hops, sort_by)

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
        search_time_ms = int((time.time() - start) * 1000)
        logger.info("search_flights found %s routes in %s ms", len(routes), search_time_ms)
        return _build_search_response(routes, search_time_ms, max_hops, sort_by)
