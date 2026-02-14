"""Booking service."""
import logging
from sqlalchemy.orm import Session
from typing import List, Dict
from datetime import datetime, timezone
import uuid
from repositories.flight_repository import FlightRepository
from repositories.booking_repository import BookingRepository
from repositories.payment_repository import PaymentRepository
from primitives.status import BookingStatus, PaymentStatus
import asyncio
from utils.errors import (
    InvalidRouteError,
    InsufficientSeatsError,
    BookingNotFoundError,
    BookingExpiredError,
    ForbiddenError
)
from utils.validators import generate_booking_reference

logger = logging.getLogger(__name__)


class BookingService:
    """Service for booking operations."""

    def __init__(self, db: Session, psp_client=None):
        self.flight_repo = FlightRepository(db)
        self.booking_repo = BookingRepository(db)
        self.payment_repo = PaymentRepository(db)
        self.db = db
        self.psp_client = psp_client or self._default_psp_client()

    def _default_psp_client(self):
        """Stub that returns a payment reference for create_payment calls."""
        class Stub:
            def create_payment(self, payment_details):
                return str(uuid.uuid4())
        return Stub()
    
    def create_booking(
        self,
        user_id: uuid.UUID,
        route_data: Dict,
        num_seats: int,
        passenger_details: List[Dict],
        payment_method: str
    ) -> Dict:
        """
        Create booking with inventory lock.
        Atomic operation: lock → validate → create booking → decrement inventory.
        """
        logger.info("create_booking user_id=%s num_seats=%s segments=%s", user_id, num_seats, len(route_data.get("segments", [])))
        if len(passenger_details) != num_seats:
            logger.warning("Passenger details count mismatch: %s != %s", len(passenger_details), num_seats)
            raise ValueError("Number of passenger details must match num_seats")
        
        segments = route_data.get('segments', [])
        if not segments:
            logger.warning("create_booking invalid route: no segments")
            raise InvalidRouteError("Invalid route: no segments")
        
        # Start transaction
        try:
            # Lock all flight instances and validate availability
            locked_instances = []
            for segment in segments:
                instance_id = uuid.UUID(segment['flight_instance_id'])
                instance = self.flight_repo.lock_flight_instance(instance_id)
                
                if not instance:
                    logger.warning("Flight instance not found: %s", instance_id)
                    raise InvalidRouteError("Flight instance not found")
                
                if instance.status != 'ACTIVE':
                    logger.warning("Flight instance not available: %s status=%s", instance_id, instance.status)
                    raise InvalidRouteError("Flight is not available")
                
                if instance.seats_available < num_seats:
                    raise InsufficientSeatsError(
                        f"Only {instance.seats_available} seats available for flight {instance.id}"
                    )
                
                # Check if flight hasn't departed (compare with timezone-aware UTC now)
                if instance.departure_time < datetime.now(timezone.utc):
                    raise InvalidRouteError("Cannot book past flights")
                
                locked_instances.append((instance, segment))
            
            # Generate booking reference
            booking_reference = generate_booking_reference()
            
            # Calculate totals
            total_amount = route_data.get('total_price', 0)
            
            # Prepare segment data
            segments_data = []
            for instance, segment in locked_instances:
                price_per_seat = float(segment.get('price_per_seat', instance.base_price_per_seat))
                segments_data.append({
                    'flight_instance_id': instance.id,
                    'num_seats': num_seats,
                    'price_per_seat': price_per_seat,
                    'subtotal': price_per_seat * num_seats
                })
            
            # Create booking
            booking = self.booking_repo.create_booking(
                user_id=user_id,
                booking_reference=booking_reference,
                num_seats=num_seats,
                total_amount=total_amount,
                segments_data=segments_data
            )
            
            # Decrement inventory for all segments
            for instance, _ in locked_instances:
                success = self.flight_repo.decrement_inventory(instance.id, num_seats)
                if not success:
                    # Rollback - this shouldn't happen after lock, but handle it
                    self.db.rollback()
                    raise InsufficientSeatsError("Failed to reserve seats")
            
            # Create payment record
            payment_reference = self.psp_client.create_payment(
                payment_details={
                    "booking_id": booking.id,
                    "amount": total_amount,
                    "payment_method": payment_method
                }
            )
            payment = self.payment_repo.create_payment(
                booking_id=booking.id,
                amount=total_amount,
                payment_method=payment_method,
                payment_reference=payment_reference
            )
            
            self.db.commit()
            logger.info("create_booking success booking_reference=%s", booking.booking_reference)

            # Add to Redis expiry window (10s block for expires_at) for worker to process
            try:
                from cache.redis_expiry_windows import RedisExpiryWindows
                from config import settings
                store = RedisExpiryWindows(redis_url=settings.REDIS_URL)
                if store.is_available() and booking.expires_at:
                    store.add_booking_to_window(str(booking.id), booking.expires_at)
            except Exception as e:
                logger.warning("Could not add booking to expiry window: %s", e)

            # Build response
            return {
                'booking_id': str(booking.id),
                'booking_reference': booking.booking_reference,
                'status': getattr(booking.status, 'value', booking.status),
                'total_amount': float(booking.total_amount),
                'num_seats': booking.num_seats,
                'expires_at': booking.expires_at.isoformat() if booking.expires_at else None,
                'segments': [
                    {
                        'flight_number': seg.get('flight_number', ''),
                        'origin': seg.get('origin_city_code', ''),
                        'destination': seg.get('dest_city_code', ''),
                        'departure_time': seg.get('departure_time', '').isoformat() if isinstance(seg.get('departure_time'), datetime) else seg.get('departure_time', ''),
                        'arrival_time': seg.get('arrival_time', '').isoformat() if isinstance(seg.get('arrival_time'), datetime) else seg.get('arrival_time', '')
                    }
                    for seg in segments
                ],
                'payment': {
                    'payment_id': str(payment.id),
                    'status': getattr(payment.status, 'value', payment.status),
                    'payment_url': f"/api/v1/payments/{payment.id}/pay"  # Placeholder
                }
            }
        
        except Exception as e:
            self.db.rollback()
            logger.exception("create_booking failed: %s", e)
            raise
    
    def update_booking_status(self, booking):
        if booking.status != BookingStatus.PENDING:
            return
        payment = self.payment_repo.get_payment_by_booking_id(booking.id)
        if payment:
            if payment.status == PaymentStatus.CONFIRMED:
                booking.status = BookingStatus.CONFIRMED
                self.booking_repo.update_booking_status(booking.id, BookingStatus.CONFIRMED)
                self.db.commit()
            elif payment.status == PaymentStatus.FAILED:
                booking.status = BookingStatus.FAILED
                self.booking_repo.update_booking_status(booking.id, BookingStatus.FAILED)
                self.db.commit()
        if booking.expires_at < datetime.now(timezone.utc):
            booking.status = BookingStatus.FAILED
            self.booking_repo.update_booking_status(booking.id, BookingStatus.FAILED)
            self.db.commit()
            if payment:
                asyncio.run(self.psp_client.cancel_payment(payment.payment_reference))
        
    
    def fetch_booking(
        self,
        booking_reference: str,
        user_id: uuid.UUID
    ) -> Dict:
        """Fetch booking by reference with authorization check."""
        logger.info("fetch_booking ref=%s user_id=%s", booking_reference, user_id)
        booking = self.booking_repo.get_booking_by_reference(booking_reference)
        
        if not booking:
            logger.warning("fetch_booking not found: %s", booking_reference)
            raise BookingNotFoundError(booking_reference)
        
        # Check authorization
        if booking.user_id != user_id:
            logger.warning("fetch_booking forbidden: ref=%s user_id=%s", booking_reference, user_id)
            raise ForbiddenError("Booking belongs to different user")
        
        self.update_booking_status(booking)
        # Get payment
        payment = self.payment_repo.get_payment_by_booking_id(booking.id)

        # Build response with full details
        segments_data = []
        for segment in booking.segments:
            fi = segment.flight_instance
            f = fi.flight
            segments_data.append({
                'segment_id': str(segment.id),
                'flight_number': f.flight_number,
                'origin': {
                    'code': f.origin_city.code if f.origin_city else '',
                    'name': f.origin_city.name if f.origin_city else ''
                },
                'destination': {
                    'code': f.dest_city.code if f.dest_city else '',
                    'name': f.dest_city.name if f.dest_city else ''
                },
                'departure_time': fi.departure_time.isoformat(),
                'arrival_time': fi.arrival_time.isoformat(),
                'price_per_seat': float(segment.price_per_seat)
            })
        
        payment_data = None
        if payment:
            payment_data = {
                'payment_id': str(payment.id),
                'status': getattr(payment.status, 'value', payment.status),
                'amount': float(payment.amount),
                'payment_method': payment.payment_method,
                'transaction_id': payment.transaction_id,
                'paid_at': payment.updated_at.isoformat() if payment.status == PaymentStatus.CONFIRMED else None
            }
        
        return {
            'booking_id': str(booking.id),
            'booking_reference': booking.booking_reference,
            'status': getattr(booking.status, 'value', booking.status),
            'user_id': str(booking.user_id),
            'total_amount': float(booking.total_amount),
            'num_seats': booking.num_seats,
            'created_at': booking.created_at.isoformat(),
            'segments': segments_data,
            'payment': payment_data
        }
