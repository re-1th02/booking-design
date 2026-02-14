"""Booking repository."""
from sqlalchemy.orm import Session
from sqlalchemy import and_
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta
import uuid
from models.booking import Booking
from models.booking_segment import BookingSegment
from primitives.status import BookingStatus
from config import settings


class BookingRepository:
    """Repository for booking-related database operations."""
    
    def __init__(self, db: Session):
        self.db = db
    
    def create_booking(
        self,
        user_id: uuid.UUID,
        booking_reference: str,
        num_seats: int,
        total_amount: float,
        segments_data: List[Dict],
        booking_details: Optional[Dict[str, Any]] = None,
    ) -> Booking:
        """Create booking with segments in a transaction."""
        expires_at = datetime.utcnow() + timedelta(minutes=settings.BOOKING_EXPIRY_MINUTES)
        details = booking_details if booking_details is not None else {}

        booking = Booking(
            user_id=user_id,
            booking_reference=booking_reference,
            status=BookingStatus.PENDING,
            num_seats=num_seats,
            total_amount=total_amount,
            booking_details=details,
            expires_at=expires_at
        )
        
        self.db.add(booking)
        self.db.flush()  # Get booking.id
        
        # Create segments
        for idx, segment_data in enumerate(segments_data, start=1):
            segment = BookingSegment(
                booking_id=booking.id,
                flight_instance_id=segment_data['flight_instance_id'],
                segment_order=idx,
                num_seats=segment_data['num_seats'],
                price_per_seat=segment_data['price_per_seat'],
                subtotal=segment_data['subtotal']
            )
            self.db.add(segment)
        
        self.db.commit()
        self.db.refresh(booking)
        return booking
    
    def get_booking_by_reference(
        self,
        booking_reference: str
    ) -> Optional[Booking]:
        """Get booking by reference with segments and payment."""
        return self.db.query(Booking).filter(
            Booking.booking_reference == booking_reference
        ).first()
    
    def get_booking_by_id(self, booking_id: uuid.UUID) -> Optional[Booking]:
        """Get booking by ID."""
        return self.db.query(Booking).filter(Booking.id == booking_id).first()
    
    def update_booking_status(
        self,
        booking_id: uuid.UUID,
        status: str
    ) -> bool:
        """Update booking status."""
        booking = self.db.query(Booking).filter(Booking.id == booking_id).first()
        if not booking:
            return False
        
        booking.status = status if isinstance(status, BookingStatus) else BookingStatus(status)
        booking.updated_at = datetime.utcnow()
        self.db.commit()
        return True
    
    def get_user_bookings(
        self,
        user_id: uuid.UUID,
        limit: int = 50
    ) -> List[Booking]:
        """Get user's bookings."""
        return self.db.query(Booking).filter(
            Booking.user_id == user_id
        ).order_by(Booking.created_at.desc()).limit(limit).all()
    
    def expire_pending_bookings(self) -> int:
        """Mark expired pending bookings as FAILED."""
        expired_count = self.db.query(Booking).filter(
            and_(
                Booking.status == BookingStatus.PENDING,
                Booking.expires_at < datetime.utcnow()
            )
        ).update({
            Booking.status: BookingStatus.FAILED,
            Booking.updated_at: datetime.utcnow()
        })
        
        self.db.commit()
        return expired_count
