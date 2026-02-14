"""Admin controller: ingest flights."""
import logging
from typing import Optional

from sqlalchemy.orm import Session
from datetime import datetime, date

from repositories.flight_repository import FlightRepository

logger = logging.getLogger(__name__)


class AdminController:
    """Handles admin operations."""

    def __init__(self, db: Session, route_cache: Optional["RedisRouteCache"] = None):
        self.db = db
        self.flight_repo = FlightRepository(db)
        if route_cache is not None:
            self._route_cache = route_cache
        else:
            try:
                from config import settings
                from cache.redis_route_cache import RedisRouteCache
                self._route_cache = RedisRouteCache(redis_url=settings.REDIS_URL, ttl_seconds=settings.ROUTE_CACHE_TTL_SECONDS)
            except Exception:
                self._route_cache = None

    def ingest_flight(self, request_data: dict) -> dict:
        """Ingest flight and instances. Returns dict with flight_id, instances_created, instances."""
        flight_number = request_data.get("flight_number", "")
        logger.info("ingest_flight flight_number=%s origin=%s dest=%s", flight_number, request_data.get("origin_code"), request_data.get("dest_code"))
        origin_city = self.flight_repo.get_city_by_code(request_data["origin_code"].upper())
        if not origin_city:
            logger.warning("ingest_flight origin city not found: %s", request_data["origin_code"])
            raise ValueError(f"Origin city '{request_data['origin_code']}' not found")
        dest_city = self.flight_repo.get_city_by_code(request_data["dest_code"].upper())
        if not dest_city:
            logger.warning("ingest_flight dest city not found: %s", request_data["dest_code"])
            raise ValueError(f"Destination city '{request_data['dest_code']}' not found")

        departure_time = datetime.strptime(request_data["scheduled_departure_time"], "%H:%M:%S").time()
        arrival_time = datetime.strptime(request_data["scheduled_arrival_time"], "%H:%M:%S").time()
        departure_dt = datetime.combine(date.today(), departure_time)
        arrival_dt = datetime.combine(date.today(), arrival_time)
        if arrival_dt < departure_dt:
            arrival_dt = datetime.combine(date.today() + date.resolution, arrival_time)
        duration_minutes = int((arrival_dt - departure_dt).total_seconds() / 60)

        instances = request_data.get("instances", [])
        cost_per_seat = instances[0]["base_price_per_seat"] if instances else 0
        flight_date = (
            datetime.strptime(instances[0]["flight_date"], "%Y-%m-%d").date()
            if instances
            else date.today()
        )
        flight = self.flight_repo.get_or_create_flight(
            flight_number=request_data["flight_number"],
            origin_city_code=origin_city.code,
            dest_city_code=dest_city.code,
            flight_data={
                "scheduled_departure_time": departure_time,
                "scheduled_arrival_time": arrival_time,
                "duration_minutes": duration_minutes,
                "total_seats": request_data["total_seats"],
                "cost_per_seat": cost_per_seat,
            },
        )

        created_instances = []
        for instance_data in request_data["instances"]:
            flight_date = datetime.strptime(instance_data["flight_date"], "%Y-%m-%d").date()
            departure_datetime = datetime.combine(flight_date, departure_time)
            arrival_datetime = datetime.combine(flight_date, arrival_time)
            if arrival_datetime < departure_datetime:
                arrival_datetime = datetime.combine(flight_date + date.resolution, arrival_time)
            fi = self.flight_repo.create_flight_instance({
                "flight_id": flight.id,
                "flight_date": flight_date,
                "departure_time": departure_datetime,
                "arrival_time": arrival_datetime,
                "seats_available": instance_data["seats_available"],
                "seats_total": request_data["total_seats"],
                "base_price_per_seat": instance_data["base_price_per_seat"],
                "status": instance_data.get("status", "ACTIVE"),
            })
            created_instances.append({
                "flight_instance_id": str(fi.id),
                "flight_date": instance_data["flight_date"],
                "status": fi.status,
            })

        logger.info("ingest_flight success flight_id=%s instances_created=%s", flight.id, len(created_instances))
        if self._route_cache and self._route_cache.is_available:
            instance_dates = [datetime.strptime(inst["flight_date"], "%Y-%m-%d").date() for inst in request_data["instances"]]
            self._route_cache.invalidate_for_flight(
                origin_code=origin_city.code,
                dest_code=dest_city.code,
                flight_dates=instance_dates,
            )
        return {
            "flight_id": str(flight.id),
            "instances_created": len(created_instances),
            "instances": created_instances,
        }
