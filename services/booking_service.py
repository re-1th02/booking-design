"""Booking service: create booking (with inventory lock), fetch booking, sync status."""
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

from sqlalchemy.orm import Session

from primitives.status import BookingStatus, PaymentStatus
from repositories.booking_repository import BookingRepository
from repositories.flight_repository import FlightRepository
from repositories.payment_repository import PaymentRepository
from utils.errors import (
    BookingNotFoundError,
    ForbiddenError,
    InsufficientSeatsError,
    InvalidRouteError,
)
from utils.validators import generate_booking_reference

logger = logging.getLogger(__name__)


def _status_value(status: Any) -> str:
    """Serialize status enum to string for API responses."""
    return getattr(status, "value", status)


def _default_psp_client():
    """Stub PSP client that returns a random payment reference (when no real PSP is configured)."""
    class Stub:
        def create_payment(self, payment_details):
            return str(uuid.uuid4())
    return Stub()


class BookingService:
    """Create bookings with inventory lock; fetch booking; sync booking status from payment/expiry."""

    def __init__(self, db: Session, psp_client=None):
        self.db = db
        self.flight_repo = FlightRepository(db)
        self.booking_repo = BookingRepository(db)
        self.payment_repo = PaymentRepository(db)
        self.psp_client = psp_client or _default_psp_client()

    def _lock_and_validate_segments(
        self, segments: List[Dict], num_seats: int
    ) -> List[Tuple[Any, Dict]]:
        """Lock each flight instance and validate availability. Returns list of (instance, segment)."""
        locked = []
        now_utc = datetime.now(timezone.utc)
        for segment in segments:
            instance_id = uuid.UUID(segment["flight_instance_id"])
            instance = self.flight_repo.lock_flight_instance(instance_id)
            if not instance:
                logger.warning("Flight instance not found: %s", instance_id)
                raise InvalidRouteError("Flight instance not found")
            if instance.status != "ACTIVE":
                logger.warning("Flight instance not available: %s status=%s", instance_id, instance.status)
                raise InvalidRouteError("Flight is not available")
            if instance.seats_available < num_seats:
                raise InsufficientSeatsError(
                    f"Only {instance.seats_available} seats available for flight {instance.id}"
                )
            if instance.departure_time < now_utc:
                raise InvalidRouteError("Cannot book past flights")
            locked.append((instance, segment))
        return locked

    def _add_booking_to_expiry_window(self, booking_id: uuid.UUID, expires_at: datetime) -> None:
        """Register booking in Redis expiry window for the expiry-processor worker."""
        try:
            from config import settings
            from cache.redis_expiry_windows import RedisExpiryWindows
            store = RedisExpiryWindows(redis_url=settings.REDIS_URL)
            if store.is_available() and expires_at:
                store.add_booking_to_window(str(booking_id), expires_at)
        except Exception as e:
            logger.warning("Could not add booking to expiry window: %s", e)

    def create_booking(
        self,
        user_id: uuid.UUID,
        route_data: Dict,
        num_seats: int,
        passenger_details: List[Dict],
        payment_method: str,
    ) -> Dict:
        """
        Create booking with inventory lock.
        Atomic: lock instances → validate → create booking + segments → decrement inventory → payment.
        """
        logger.info(
            "create_booking user_id=%s num_seats=%s segments=%s",
            user_id, num_seats, len(route_data.get("segments", [])),
        )
        if len(passenger_details) != num_seats:
            raise ValueError("Number of passenger details must match num_seats")
        segments = route_data.get("segments", [])
        if not segments:
            raise InvalidRouteError("Invalid route: no segments")

        try:
            locked_instances = self._lock_and_validate_segments(segments, num_seats)
            booking_reference = generate_booking_reference()
            total_amount = route_data.get("total_price", 0)

            segments_data = [
                {
                    "flight_instance_id": inst.id,
                    "num_seats": num_seats,
                    "price_per_seat": float(seg.get("price_per_seat", inst.base_price_per_seat)),
                    "subtotal": float(seg.get("price_per_seat", inst.base_price_per_seat)) * num_seats,
                }
                for inst, seg in locked_instances
            ]

            booking = self.booking_repo.create_booking(
                user_id=user_id,
                booking_reference=booking_reference,
                num_seats=num_seats,
                total_amount=total_amount,
                segments_data=segments_data,
            )

            for instance, _ in locked_instances:
                ok = self.flight_repo.decrement_inventory(instance.id, num_seats)
                if not ok:
                    self.db.rollback()
                    raise InsufficientSeatsError("Failed to reserve seats")

            payment_reference = self.psp_client.create_payment(
                payment_details={
                    "booking_id": str(booking.id),
                    "amount": total_amount,
                    "payment_method": payment_method,
                },
            )
            payment = self.payment_repo.create_payment(
                booking_id=booking.id,
                amount=total_amount,
                payment_method=payment_method,
                payment_reference=payment_reference,
            )

            self.db.commit()
            logger.info("create_booking success booking_reference=%s", booking.booking_reference)
            self._add_booking_to_expiry_window(booking.id, booking.expires_at)

            return self._build_create_booking_response(booking, payment, segments)
        except Exception as e:
            self.db.rollback()
            logger.exception("create_booking failed: %s", e)
            raise

    def _build_create_booking_response(
        self, booking: Any, payment: Any, route_segments: List[Dict]
    ) -> Dict:
        """Build API response dict for create_booking."""
        def _segment_dt(seg: Dict, key: str) -> str:
            val = seg.get(key)
            return val.isoformat() if isinstance(val, datetime) else (val or "")

        return {
            "booking_id": str(booking.id),
            "booking_reference": booking.booking_reference,
            "status": _status_value(booking.status),
            "total_amount": float(booking.total_amount),
            "num_seats": booking.num_seats,
            "expires_at": booking.expires_at.isoformat() if booking.expires_at else None,
            "segments": [
                {
                    "flight_number": seg.get("flight_number", ""),
                    "origin": seg.get("origin_city_code", ""),
                    "destination": seg.get("dest_city_code", ""),
                    "departure_time": _segment_dt(seg, "departure_time"),
                    "arrival_time": _segment_dt(seg, "arrival_time"),
                }
                for seg in route_segments
            ],
            "payment": {
                "payment_id": str(payment.id),
                "status": _status_value(payment.status),
                "payment_url": f"/api/v1/payments/{payment.id}/pay",
            },
        }

    def update_booking_status(self, booking: Any) -> None:
        """Sync booking status from payment or expiry: CONFIRMED/FAILED. No-op if not PENDING."""
        if booking.status != BookingStatus.PENDING:
            return
        payment = self.payment_repo.get_payment_by_booking_id(booking.id)
        if payment:
            if payment.status == PaymentStatus.CONFIRMED:
                booking.status = BookingStatus.CONFIRMED
                self.booking_repo.update_booking_status(booking.id, BookingStatus.CONFIRMED)
                self.db.commit()
                return
            if payment.status == PaymentStatus.FAILED:
                booking.status = BookingStatus.FAILED
                self.booking_repo.update_booking_status(booking.id, BookingStatus.FAILED)
                self.db.commit()
                return
        if booking.expires_at and booking.expires_at < datetime.now(timezone.utc):
            if payment and hasattr(self.psp_client, "cancel_payment"):
                try:
                    import asyncio
                    if asyncio.iscoroutinefunction(self.psp_client.cancel_payment):
                        asyncio.run(self.psp_client.cancel_payment(payment.payment_reference))
                    else:
                        self.psp_client.cancel_payment(payment.payment_reference)
                except Exception as e:
                    logger.warning("Could not cancel payment on expiry: %s", e)
            booking.status = BookingStatus.FAILED
            self.booking_repo.update_booking_status(booking.id, BookingStatus.FAILED)
            self.db.commit()
        
    
    def fetch_booking(self, booking_reference: str, user_id: uuid.UUID) -> Dict:
        """Fetch booking by reference; ensure current user owns it. Syncs status from payment/expiry."""
        logger.info("fetch_booking ref=%s user_id=%s", booking_reference, user_id)
        booking = self.booking_repo.get_booking_by_reference(booking_reference)
        if not booking:
            raise BookingNotFoundError(booking_reference)
        if booking.user_id != user_id:
            raise ForbiddenError("Booking belongs to different user")

        self.update_booking_status(booking)
        payment = self.payment_repo.get_payment_by_booking_id(booking.id)
        return self._build_fetch_booking_response(booking, payment)

    def _build_fetch_booking_response(self, booking: Any, payment: Any) -> Dict:
        """Build API response dict for fetch_booking."""
        segments_data = []
        for segment in booking.segments:
            fi = segment.flight_instance
            f = fi.flight
            origin = f.origin_city
            dest = f.dest_city
            segments_data.append({
                "segment_id": str(segment.id),
                "flight_number": f.flight_number,
                "origin": {"code": origin.code if origin else "", "name": origin.name if origin else ""},
                "destination": {"code": dest.code if dest else "", "name": dest.name if dest else ""},
                "departure_time": fi.departure_time.isoformat(),
                "arrival_time": fi.arrival_time.isoformat(),
                "price_per_seat": float(segment.price_per_seat),
            })
        payment_data = None
        if payment:
            payment_data = {
                "payment_id": str(payment.id),
                "status": _status_value(payment.status),
                "amount": float(payment.amount),
                "payment_method": payment.payment_method,
                "transaction_id": payment.transaction_id,
                "paid_at": payment.updated_at.isoformat() if payment.status == PaymentStatus.CONFIRMED else None,
            }
        return {
            "booking_id": str(booking.id),
            "booking_reference": booking.booking_reference,
            "status": _status_value(booking.status),
            "user_id": str(booking.user_id),
            "total_amount": float(booking.total_amount),
            "num_seats": booking.num_seats,
            "created_at": booking.created_at.isoformat(),
            "segments": segments_data,
            "payment": payment_data,
        }
