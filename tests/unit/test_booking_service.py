"""Unit tests for BookingService with mocked repositories."""
import uuid
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock, patch, AsyncMock
import pytest
from utils.errors import InvalidRouteError, InsufficientSeatsError, BookingNotFoundError, ForbiddenError
from services.booking_service import BookingService
from primitives.status import BookingStatus, PaymentStatus


@pytest.fixture
def mock_db():
    return MagicMock()


@pytest.fixture
def route_data(mock_flight_instance, mock_flight):
    fi, f = mock_flight_instance, mock_flight
    return {
        "segments": [
            {
                "flight_instance_id": str(fi.id),
                "price_per_seat": float(fi.base_price_per_seat),
                "flight_number": f.flight_number,
                "origin_city_code": f.origin_city_code,
                "dest_city_code": f.dest_city_code,
                "departure_time": fi.departure_time,
                "arrival_time": fi.arrival_time,
            }
        ],
        "total_price": 4500.00,
    }


@pytest.fixture
def passenger_details():
    return [
        {"name": "John Doe", "age": 30, "id_type": "AADHAAR", "id_number": "1234-5678-9012"}
    ]


@pytest.fixture
def mock_psp_client():
    psp = MagicMock()
    psp.create_payment.return_value = "psp-ref-123"
    return psp


class TestBookingServiceCreateBooking:
    def test_create_booking_success(
        self,
        mock_db,
        mock_user,
        mock_flight_instance,
        mock_flight,
        route_data,
        passenger_details,
        mock_psp_client,
    ):
        mock_flight_repo = MagicMock()
        mock_flight_repo.lock_flight_instance.return_value = mock_flight_instance
        mock_flight_repo.decrement_inventory.return_value = True

        mock_booking_repo = MagicMock()
        mock_booking = MagicMock()
        mock_booking.id = uuid.uuid4()
        mock_booking.booking_reference = "IN6EXYZ123"
        mock_booking.status = BookingStatus.PENDING
        mock_booking.total_amount = 4500.00
        mock_booking.num_seats = 1
        mock_booking.expires_at = None
        mock_booking_repo.create_booking.return_value = mock_booking

        mock_payment_repo = MagicMock()
        mock_payment = MagicMock()
        mock_payment.id = uuid.uuid4()
        mock_payment.status = PaymentStatus.PENDING
        mock_payment_repo.create_payment.return_value = mock_payment

        with (
            patch("services.booking_service.FlightRepository", return_value=mock_flight_repo),
            patch("services.booking_service.BookingRepository", return_value=mock_booking_repo),
            patch("services.booking_service.PaymentRepository", return_value=mock_payment_repo),
            patch("services.booking_service.generate_booking_reference", return_value="IN6EXYZ123"),
        ):
            service = BookingService(mock_db, psp_client=mock_psp_client)
            result = service.create_booking(
                user_id=mock_user.id,
                route_data=route_data,
                num_seats=1,
                passenger_details=passenger_details,
                payment_method="CREDIT_CARD",
            )

        assert result["booking_reference"] == "IN6EXYZ123"
        assert result["status"] == "PENDING"
        assert result["total_amount"] == 4500.00
        assert "payment" in result and result["payment"]["status"] == "PENDING"
        mock_flight_repo.lock_flight_instance.assert_called_once()
        mock_booking_repo.create_booking.assert_called_once()
        mock_flight_repo.decrement_inventory.assert_called_once()
        mock_payment_repo.create_payment.assert_called_once()
        mock_psp_client.create_payment.assert_called_once()

    def test_create_booking_raises_invalid_route_when_no_segments(
        self, mock_db, mock_user, passenger_details
    ):
        service = BookingService(mock_db)
        with pytest.raises(InvalidRouteError, match="no segments"):
            service.create_booking(
                user_id=mock_user.id,
                route_data={"segments": [], "total_price": 0},
                num_seats=1,
                passenger_details=passenger_details,
                payment_method="CREDIT_CARD",
            )

    def test_create_booking_raises_when_passenger_count_mismatch(
        self, mock_db, mock_user, route_data
    ):
        service = BookingService(mock_db)
        with pytest.raises(ValueError, match="match num_seats"):
            service.create_booking(
                user_id=mock_user.id,
                route_data=route_data,
                num_seats=2,
                passenger_details=[{"name": "One", "age": 25, "id_type": "AADHAAR", "id_number": "1"}],
                payment_method="CREDIT_CARD",
            )

    def test_create_booking_raises_insufficient_seats(
        self,
        mock_db,
        mock_user,
        mock_flight_instance,
        route_data,
        passenger_details,
    ):
        mock_flight_instance.seats_available = 0
        mock_flight_repo = MagicMock()
        mock_flight_repo.lock_flight_instance.return_value = mock_flight_instance

        with patch("services.booking_service.FlightRepository", return_value=mock_flight_repo):
            service = BookingService(mock_db)
            with pytest.raises(InsufficientSeatsError):
                service.create_booking(
                    user_id=mock_user.id,
                    route_data=route_data,
                    num_seats=1,
                    passenger_details=passenger_details,
                    payment_method="CREDIT_CARD",
                )

    def test_create_booking_raises_when_flight_instance_not_found(
        self, mock_db, mock_user, route_data, passenger_details
    ):
        mock_flight_repo = MagicMock()
        mock_flight_repo.lock_flight_instance.return_value = None

        with patch("services.booking_service.FlightRepository", return_value=mock_flight_repo):
            service = BookingService(mock_db)
            with pytest.raises(InvalidRouteError, match="Flight instance not found"):
                service.create_booking(
                    user_id=mock_user.id,
                    route_data=route_data,
                    num_seats=1,
                    passenger_details=passenger_details,
                    payment_method="CREDIT_CARD",
                )

    def test_create_booking_raises_when_flight_not_active(
        self, mock_db, mock_user, mock_flight_instance, route_data, passenger_details
    ):
        mock_flight_instance.status = "CANCELLED"
        mock_flight_repo = MagicMock()
        mock_flight_repo.lock_flight_instance.return_value = mock_flight_instance

        with patch("services.booking_service.FlightRepository", return_value=mock_flight_repo):
            service = BookingService(mock_db)
            with pytest.raises(InvalidRouteError, match="not available"):
                service.create_booking(
                    user_id=mock_user.id,
                    route_data=route_data,
                    num_seats=1,
                    passenger_details=passenger_details,
                    payment_method="CREDIT_CARD",
                )

    def test_create_booking_raises_when_past_flight(
        self, mock_db, mock_user, mock_flight_instance, route_data, passenger_details
    ):
        mock_flight_instance.departure_time = datetime.now(timezone.utc) - timedelta(hours=1)
        mock_flight_repo = MagicMock()
        mock_flight_repo.lock_flight_instance.return_value = mock_flight_instance

        with patch("services.booking_service.FlightRepository", return_value=mock_flight_repo):
            service = BookingService(mock_db)
            with pytest.raises(InvalidRouteError, match="past flights"):
                service.create_booking(
                    user_id=mock_user.id,
                    route_data=route_data,
                    num_seats=1,
                    passenger_details=passenger_details,
                    payment_method="CREDIT_CARD",
                )


class TestBookingServiceFetchBooking:
    def test_fetch_booking_raises_not_found(self, mock_db, mock_user):
        mock_booking_repo = MagicMock()
        mock_booking_repo.get_booking_by_reference.return_value = None

        with patch("services.booking_service.BookingRepository", return_value=mock_booking_repo):
            service = BookingService(mock_db)
            with pytest.raises(BookingNotFoundError):
                service.fetch_booking(
                    booking_reference="IN6ENOTFOUND",
                    user_id=mock_user.id,
                )

    def test_fetch_booking_raises_forbidden_when_different_user(
        self, mock_db, mock_user, mock_booking
    ):
        other_user_id = uuid.uuid4()
        mock_booking.user_id = mock_user.id
        mock_booking_repo = MagicMock()
        mock_booking_repo.get_booking_by_reference.return_value = mock_booking

        mock_payment_repo = MagicMock()

        with (
            patch("services.booking_service.BookingRepository", return_value=mock_booking_repo),
            patch("services.booking_service.PaymentRepository", return_value=mock_payment_repo),
        ):
            service = BookingService(mock_db)
            with pytest.raises(ForbiddenError):
                service.fetch_booking(
                    booking_reference=mock_booking.booking_reference,
                    user_id=other_user_id,
                )

    def test_fetch_booking_success_returns_booking_and_payment(
        self, mock_db, mock_user, mock_booking, mock_flight, mock_flight_instance, mock_city, mock_city_bom
    ):
        mock_booking.user_id = mock_user.id
        mock_booking.status = BookingStatus.CONFIRMED
        mock_booking.created_at = datetime.now(timezone.utc)

        mock_segment = MagicMock()
        mock_segment.id = uuid.uuid4()
        mock_segment.flight_instance = mock_flight_instance
        mock_segment.price_per_seat = 4500.00
        mock_flight_instance.flight = mock_flight
        mock_flight.origin_city = mock_city
        mock_flight.dest_city = mock_city_bom
        mock_booking.segments = [mock_segment]

        mock_payment = MagicMock()
        mock_payment.id = uuid.uuid4()
        mock_payment.status = PaymentStatus.CONFIRMED
        mock_payment.amount = 9000.00
        mock_payment.payment_method = "CREDIT_CARD"
        mock_payment.transaction_id = "TXN123"
        mock_payment.updated_at = datetime.now(timezone.utc)

        mock_booking_repo = MagicMock()
        mock_booking_repo.get_booking_by_reference.return_value = mock_booking
        mock_booking_repo.update_booking_status = MagicMock()

        mock_payment_repo = MagicMock()
        mock_payment_repo.get_payment_by_booking_id.return_value = mock_payment

        with (
            patch("services.booking_service.BookingRepository", return_value=mock_booking_repo),
            patch("services.booking_service.PaymentRepository", return_value=mock_payment_repo),
        ):
            service = BookingService(mock_db)
            result = service.fetch_booking(
                booking_reference=mock_booking.booking_reference,
                user_id=mock_user.id,
            )

        assert result["booking_reference"] == mock_booking.booking_reference
        assert result["status"] == "CONFIRMED"
        assert result["payment"] is not None
        assert result["payment"]["status"] == "CONFIRMED"
        assert result["payment"]["transaction_id"] == "TXN123"
        assert len(result["segments"]) == 1
        assert result["segments"][0]["flight_number"] == mock_flight.flight_number


class TestBookingServiceUpdateBookingStatus:
    def test_update_booking_status_no_op_when_not_pending(self, mock_db, mock_booking):
        mock_booking.status = BookingStatus.CONFIRMED
        mock_booking_repo = MagicMock()
        mock_payment_repo = MagicMock()

        with (
            patch("services.booking_service.BookingRepository", return_value=mock_booking_repo),
            patch("services.booking_service.PaymentRepository", return_value=mock_payment_repo),
        ):
            service = BookingService(mock_db)
            service.update_booking_status(mock_booking)

        mock_booking_repo.update_booking_status.assert_not_called()
        mock_payment_repo.get_payment_by_booking_id.assert_not_called()

    def test_update_booking_status_updates_to_confirmed_when_payment_confirmed(
        self, mock_db, mock_booking
    ):
        mock_booking.status = BookingStatus.PENDING
        mock_booking.expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)
        mock_payment = MagicMock()
        mock_payment.status = PaymentStatus.CONFIRMED
        mock_booking_repo = MagicMock()
        mock_payment_repo = MagicMock()
        mock_payment_repo.get_payment_by_booking_id.return_value = mock_payment

        with (
            patch("services.booking_service.BookingRepository", return_value=mock_booking_repo),
            patch("services.booking_service.PaymentRepository", return_value=mock_payment_repo),
        ):
            service = BookingService(mock_db)
            service.update_booking_status(mock_booking)

        mock_booking_repo.update_booking_status.assert_called_with(
            mock_booking.id, BookingStatus.CONFIRMED
        )
        assert mock_booking.status == BookingStatus.CONFIRMED
        mock_db.commit.assert_called()

    def test_update_booking_status_updates_to_failed_when_payment_failed(
        self, mock_db, mock_booking
    ):
        mock_booking.status = BookingStatus.PENDING
        mock_booking.expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)
        mock_payment = MagicMock()
        mock_payment.status = PaymentStatus.FAILED
        mock_booking_repo = MagicMock()
        mock_payment_repo = MagicMock()
        mock_payment_repo.get_payment_by_booking_id.return_value = mock_payment

        with (
            patch("services.booking_service.BookingRepository", return_value=mock_booking_repo),
            patch("services.booking_service.PaymentRepository", return_value=mock_payment_repo),
        ):
            service = BookingService(mock_db)
            service.update_booking_status(mock_booking)

        mock_booking_repo.update_booking_status.assert_called_with(
            mock_booking.id, BookingStatus.FAILED
        )
        assert mock_booking.status == BookingStatus.FAILED
        mock_db.commit.assert_called()

    def test_update_booking_status_updates_to_failed_when_expired_and_cancels_payment(
        self, mock_db, mock_booking
    ):
        mock_booking.status = BookingStatus.PENDING
        mock_booking.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        mock_payment = MagicMock()
        mock_payment.status = PaymentStatus.PENDING
        mock_payment.payment_reference = "psp-ref-123"
        mock_booking_repo = MagicMock()
        mock_payment_repo = MagicMock()
        mock_payment_repo.get_payment_by_booking_id.return_value = mock_payment
        mock_psp = MagicMock()
        mock_psp.cancel_payment = AsyncMock(return_value=True)

        with (
            patch("services.booking_service.BookingRepository", return_value=mock_booking_repo),
            patch("services.booking_service.PaymentRepository", return_value=mock_payment_repo),
        ):
            service = BookingService(mock_db, psp_client=mock_psp)
            service.update_booking_status(mock_booking)

        mock_booking_repo.update_booking_status.assert_called_with(
            mock_booking.id, BookingStatus.FAILED
        )
        mock_db.commit.assert_called()
        mock_psp.cancel_payment.assert_called_once_with("psp-ref-123")
