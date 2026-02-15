"""Flight repository."""
from sqlalchemy.orm import Session
from sqlalchemy import and_, func
from typing import List, Optional, Dict, Callable
from datetime import date, datetime, timedelta
import uuid

from models.booking import Booking
from models.booking_segment import BookingSegment
from models.city import City
from models.flight import Flight
from models.flight_instance import FlightInstance
from primitives.status import BookingStatus


class FlightRepository:
    """Repository for flight-related database operations."""
    
    def __init__(self, db: Session):
        self.db = db
    
    def get_city_by_code(self, code: str) -> Optional[City]:
        """Get city by IATA code."""
        return self.db.query(City).filter(City.code == code.upper()).first()
    
    def get_city_by_id(self, city_id: uuid.UUID) -> Optional[City]:
        """Get city by ID."""
        return self.db.query(City).filter(City.id == city_id).first()
    
    def search_routes(
        self,
        origin_code: str,
        dest_code: str,
        flight_date: date,
        num_seats: int,
        max_hops: int = 3,
        sort_by: str = "cheapest",
        limit: int = 10,
    ) -> List[Dict]:
        """
        Search for routes. Uses specialized DB ordering for direct flights;
        multi-hop is sorted in memory then merged. Returns at most `limit`
        routes (default 10), ordered by sort_by (cheapest or fastest).
        """
        origin_code = origin_code.upper()
        dest_code = dest_code.upper()

        # Direct flights (1 hop) with DB-level ORDER BY
        direct_q = (
            self.db.query(FlightInstance, Flight)
            .join(Flight, FlightInstance.flight_id == Flight.id)
            .filter(
                and_(
                    Flight.origin_city_code == origin_code,
                    Flight.dest_city_code == dest_code,
                    FlightInstance.flight_date == flight_date,
                    FlightInstance.seats_available >= num_seats,
                    FlightInstance.status == "ACTIVE",
                )
            )
        )
        if sort_by == "fastest":
            direct_q = direct_q.order_by(Flight.duration_minutes.asc())
        else:
            direct_q = direct_q.order_by(FlightInstance.base_price_per_seat.asc())
        direct_flights = direct_q.all()

        direct_routes = []
        for fi, f in direct_flights:
            direct_routes.append({
                "route_id": str(fi.id),
                "segments": [{
                    "flight_instance_id": str(fi.id),
                    "flight_id": str(fi.flight_id),
                    "flight_number": f.flight_number,
                    "origin_city_code": f.origin_city_code,
                    "dest_city_code": f.dest_city_code,
                    "departure_time": fi.departure_time,
                    "arrival_time": fi.arrival_time,
                    "price_per_seat": float(fi.base_price_per_seat),
                    "seats_available": fi.seats_available,
                }],
                "num_segments": 1,
                "total_price": float(fi.base_price_per_seat) * num_seats,
                "total_duration_minutes": f.duration_minutes,
            })

        if max_hops <= 1:
            return direct_routes[:limit]

        multi_hop_routes = self._find_multi_hop_routes(
            origin_code, dest_code, flight_date, num_seats, max_hops=max_hops, sort_by=sort_by
        )
        merged = self._merge_sorted_routes(direct_routes, multi_hop_routes, sort_by)
        return merged[:limit]

    def _route_sort_key(self, r: Dict, sort_by: str) -> tuple:
        """Key for ordering routes: (price, duration) or (duration, price)."""
        price = r["total_price"]
        duration = r.get("total_duration_minutes", 0)
        return (price, duration) if sort_by == "cheapest" else (duration, price)

    def _merge_sorted_routes(
        self, direct: List[Dict], multi_hop: List[Dict], sort_by: str
    ) -> List[Dict]:
        """Merge two lists already sorted by the same sort_by key (O(n))."""
        if not direct:
            return multi_hop
        if not multi_hop:
            return direct
        key_fn: Callable[[Dict], tuple] = lambda r: self._route_sort_key(r, sort_by)
        out: List[Dict] = []
        i, j = 0, 0
        while i < len(direct) and j < len(multi_hop):
            if key_fn(direct[i]) <= key_fn(multi_hop[j]):
                out.append(direct[i])
                i += 1
            else:
                out.append(multi_hop[j])
                j += 1
        out.extend(direct[i:])
        out.extend(multi_hop[j:])
        return out

    def _find_multi_hop_routes(
        self,
        origin_code: str,
        dest_code: str,
        flight_date: date,
        num_seats: int,
        max_hops: int = 2,
        sort_by: str = "cheapest",
    ) -> List[Dict]:
        """Find multi-hop routes; returns list sorted by sort_by."""
        routes = []

        # First legs: optional ORDER BY to stream cheaper/faster candidates first
        first_legs_q = (
            self.db.query(FlightInstance, Flight)
            .join(Flight, FlightInstance.flight_id == Flight.id)
            .filter(
                and_(
                    Flight.origin_city_code == origin_code,
                    FlightInstance.flight_date == flight_date,
                    FlightInstance.seats_available >= num_seats,
                    FlightInstance.status == "ACTIVE",
                )
            )
        )
        if sort_by == "fastest":
            first_legs_q = first_legs_q.order_by(Flight.duration_minutes.asc())
        else:
            first_legs_q = first_legs_q.order_by(FlightInstance.base_price_per_seat.asc())
        first_legs = first_legs_q.all()

        for first_fi, first_f in first_legs:
            intermediate_code = first_f.dest_city_code

            # Get flights from intermediate to destination
            second_legs = self.db.query(
                FlightInstance, Flight
            ).join(
                Flight, FlightInstance.flight_id == Flight.id
            ).filter(
                and_(
                    Flight.origin_city_code == intermediate_code,
                    Flight.dest_city_code == dest_code,
                    FlightInstance.flight_date == flight_date,
                    FlightInstance.departure_time >= first_fi.arrival_time + timedelta(minutes=30),  # Layover
                    FlightInstance.seats_available >= num_seats,
                    FlightInstance.status == 'ACTIVE',
                )
            ).all()

            for second_fi, second_f in second_legs:
                total_price = (float(first_fi.base_price_per_seat) + float(second_fi.base_price_per_seat)) * num_seats
                total_duration = (
                    (second_fi.arrival_time - first_fi.departure_time).total_seconds() / 60
                )
                route_id = f"{first_fi.id}_{second_fi.id}"
                routes.append({
                    "route_id": route_id,
                    "segments": [
                        {
                            "flight_instance_id": str(first_fi.id),
                            "flight_id": str(first_fi.flight_id),
                            "flight_number": first_f.flight_number,
                            "origin_city_code": first_f.origin_city_code,
                            "dest_city_code": first_f.dest_city_code,
                            "departure_time": first_fi.departure_time,
                            "arrival_time": first_fi.arrival_time,
                            "price_per_seat": float(first_fi.base_price_per_seat),
                            "seats_available": first_fi.seats_available,
                        },
                        {
                            "flight_instance_id": str(second_fi.id),
                            "flight_id": str(second_fi.flight_id),
                            "flight_number": second_f.flight_number,
                            "origin_city_code": second_f.origin_city_code,
                            "dest_city_code": second_f.dest_city_code,
                            "departure_time": second_fi.departure_time,
                            "arrival_time": second_fi.arrival_time,
                            "price_per_seat": float(second_fi.base_price_per_seat),
                            "seats_available": second_fi.seats_available,
                        },
                    ],
                    "num_segments": 2,
                    "total_price": total_price,
                    "total_duration_minutes": int(total_duration),
                })

        routes.sort(key=lambda r: self._route_sort_key(r, sort_by))
        return routes

    def lock_flight_instance(self, instance_id: uuid.UUID) -> Optional[FlightInstance]:
        """Lock flight instance row for update."""
        return self.db.query(FlightInstance).filter(
            FlightInstance.id == instance_id
        ).with_for_update().first()
    
    def decrement_inventory(
        self,
        instance_id: uuid.UUID,
        num_seats: int
    ) -> bool:
        """Decrement available seats for a flight instance."""
        instance = self.db.query(FlightInstance).filter(
            FlightInstance.id == instance_id
        ).first()
        
        if not instance:
            return False
        
        if instance.seats_available < num_seats:
            return False
        
        instance.seats_available -= num_seats
        instance.updated_at = datetime.utcnow()
        self.db.commit()
        return True

    def lock_and_recalculate_seats(self, instance_id: uuid.UUID) -> bool:
        """
        Lock the flight instance row and recalculate seats_available from CONFIRMED bookings only.
        seats_available = seats_total - SUM(segment.num_seats) for CONFIRMED bookings.
        Returns True if updated, False if instance not found.
        """
        instance = self.db.query(FlightInstance).filter(
            FlightInstance.id == instance_id
        ).with_for_update().first()

        if not instance:
            return False

        occupied_seats = (
            self.db.query(func.coalesce(func.sum(BookingSegment.num_seats), 0))
            .join(Booking, BookingSegment.booking_id == Booking.id)
            .filter(
                BookingSegment.flight_instance_id == instance_id,
                Booking.status.in_([BookingStatus.CONFIRMED, BookingStatus.PENDING]),
            )
            .scalar()
        )
        new_available = instance.seats_total - int(occupied_seats)
        instance.seats_available = max(0, min(new_available, instance.seats_total))
        instance.updated_at = datetime.utcnow()
        self.db.commit()
        return True

    def get_flight_instance(self, instance_id: uuid.UUID) -> Optional[FlightInstance]:
        """Get flight instance by ID."""
        return self.db.query(FlightInstance).filter(
            FlightInstance.id == instance_id
        ).first()
    
    def create_flight_instance(self, flight_instance_data: Dict) -> FlightInstance:
        """Create a new flight instance."""
        flight_instance = FlightInstance(**flight_instance_data)
        self.db.add(flight_instance)
        self.db.commit()
        self.db.refresh(flight_instance)
        return flight_instance
    
    def get_or_create_flight(
        self,
        flight_number: str,
        origin_city_code: str,
        dest_city_code: str,
        flight_data: Dict
    ) -> Flight:
        """Get existing flight or create new one."""
        origin_city_code = origin_city_code.upper()
        dest_city_code = dest_city_code.upper()
        flight = self.db.query(Flight).filter(
            Flight.flight_number == flight_number,
            Flight.origin_city_code == origin_city_code,
            Flight.dest_city_code == dest_city_code
        ).first()

        if not flight:
            flight = Flight(
                flight_number=flight_number,
                origin_city_code=origin_city_code,
                dest_city_code=dest_city_code,
                **flight_data
            )
            self.db.add(flight)
            self.db.commit()
            self.db.refresh(flight)

        return flight
