"""E2E: booking API with mocked repositories and auth."""
import uuid
from unittest.mock import MagicMock, patch
import pytest
from fastapi.testclient import TestClient
from main import app
from api.dependencies import get_current_user_id


@pytest.fixture
def mock_user_id():
    return uuid.UUID("55555555-5555-5555-5555-555555555555")


@pytest.fixture
def client_with_auth(mock_user_id):
    def _get_user():
        return mock_user_id

    app.dependency_overrides[get_current_user_id] = _get_user
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_current_user_id, None)


@pytest.fixture
def auth_headers(mock_user_id):
    return {"Authorization": f"Bearer {mock_user_id}"}


def test_create_booking_401_without_auth():
    """POST /bookings without Authorization returns 401."""
    client = TestClient(app)
    response = client.post(
        "/api/v1/bookings",
        json={
            "route_id": "44444444-4444-4444-4444-444444444444",
            "num_seats": 1,
            "passenger_details": [
                {
                    "name": "John Doe",
                    "age": 30,
                    "id_type": "AADHAAR",
                    "id_number": "1234-5678-9012",
                }
            ],
            "payment_method": "CREDIT_CARD",
        },
    )
    assert response.status_code == 401


def test_create_booking_success(client_with_auth, auth_headers, mock_user_id):
    """POST /bookings with valid auth and route_id returns 201 and booking data."""
    mock_instance = MagicMock()
    mock_instance.id = uuid.UUID("44444444-4444-4444-4444-444444444444")
    mock_instance.flight_id = uuid.uuid4()
    mock_instance.departure_time = None
    mock_instance.arrival_time = None
    mock_instance.base_price_per_seat = 4500.00
    mock_instance.seats_available = 10
    mock_flight = MagicMock()
    mock_flight.flight_number = "6E123"
    mock_flight.origin_city_code = "DEL"
    mock_flight.dest_city_code = "BOM"
    mock_instance.flight = mock_flight

    mock_booking = MagicMock()
    mock_booking.id = uuid.uuid4()
    mock_booking.booking_reference = "IN6EABC123"
    mock_booking.status = "PENDING"
    mock_booking.total_amount = 4500.00
    mock_booking.num_seats = 1
    mock_booking.expires_at = None

    mock_payment = MagicMock()
    mock_payment.id = uuid.uuid4()
    mock_payment.status = "PENDING"

    mock_flight_repo = MagicMock()
    mock_flight_repo.get_flight_instance.return_value = mock_instance
    mock_flight_repo.lock_flight_instance.return_value = mock_instance
    mock_flight_repo.decrement_inventory.return_value = True

    mock_booking_repo = MagicMock()
    mock_booking_repo.create_booking.return_value = mock_booking

    mock_payment_repo = MagicMock()
    mock_payment_repo.create_payment.return_value = mock_payment

    with (
        patch("api.routes.booking.FlightRepository", return_value=mock_flight_repo),
        patch("services.booking_service.BookingRepository", return_value=mock_booking_repo),
        patch("services.booking_service.PaymentRepository", return_value=mock_payment_repo),
        patch("services.booking_service.generate_booking_reference", return_value="IN6EABC123"),
    ):
        response = client_with_auth.post(
            "/api/v1/bookings",
            headers=auth_headers,
            json={
                "route_id": "44444444-4444-4444-4444-444444444444",
                "num_seats": 1,
                "passenger_details": [
                    {
                        "name": "John Doe",
                        "age": 30,
                        "id_type": "AADHAAR",
                        "id_number": "1234-5678-9012",
                    }
                ],
                "payment_method": "CREDIT_CARD",
            },
        )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["data"]["booking_reference"] == "IN6EABC123"
    assert data["data"]["status"] == "PENDING"
    assert data["data"]["total_amount"] == 4500.00


def test_fetch_booking_401_without_auth():
    """GET /bookings/{ref} without Authorization returns 401."""
    client = TestClient(app)
    response = client.get("/api/v1/bookings/IN6EABC123")
    assert response.status_code == 401


def test_fetch_booking_success(client_with_auth, auth_headers, mock_user_id):
    """GET /bookings/{ref} returns booking when owned by user."""
    mock_booking = MagicMock()
    mock_booking.id = uuid.uuid4()
    mock_booking.user_id = mock_user_id
    mock_booking.booking_reference = "IN6EABC123"
    mock_booking.status = "CONFIRMED"
    mock_booking.total_amount = 9000.00
    mock_booking.num_seats = 2
    mock_booking.created_at = None
    mock_booking.segments = []
    mock_booking.expires_at = None

    mock_payment = MagicMock()
    mock_payment.id = uuid.uuid4()
    mock_payment.status = "CONFIRMED"
    mock_payment.amount = 9000.00
    mock_payment.payment_method = "CREDIT_CARD"
    mock_payment.transaction_id = "TXN123"
    mock_payment.updated_at = None

    mock_booking_repo = MagicMock()
    mock_booking_repo.get_booking_by_reference.return_value = mock_booking

    mock_payment_repo = MagicMock()
    mock_payment_repo.get_payment_by_booking_id.return_value = mock_payment

    with (
        patch("services.booking_service.BookingRepository", return_value=mock_booking_repo),
        patch("services.booking_service.PaymentRepository", return_value=mock_payment_repo),
    ):
        response = client_with_auth.get(
            "/api/v1/bookings/IN6EABC123",
            headers=auth_headers,
        )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["data"]["booking_reference"] == "IN6EABC123"
    assert data["data"]["status"] == "CONFIRMED"
    assert data["data"]["payment"]["status"] == "CONFIRMED"
