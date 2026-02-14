"""Pytest fixtures: app, client, mock DB, mock entities."""
import os

# Set test env before any app/config imports (no real DB needed when repos are mocked)
os.environ.setdefault("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/flight_booking_test")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ.setdefault("ADMIN_TOKEN", "admin-token")

import uuid
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from main import app
from database.connection import get_db
from api.dependencies import get_current_user_id


# ----- Mock entities (used in unit and E2E) -----


@pytest.fixture
def mock_city():
    """Mock City entity."""
    city = MagicMock()
    city.id = uuid.UUID("11111111-1111-1111-1111-111111111111")
    city.code = "DEL"
    city.name = "Delhi"
    city.timezone = "Asia/Kolkata"
    return city


@pytest.fixture
def mock_city_bom():
    """Mock City entity (Mumbai)."""
    city = MagicMock()
    city.id = uuid.UUID("22222222-2222-2222-2222-222222222222")
    city.code = "BOM"
    city.name = "Mumbai"
    city.timezone = "Asia/Kolkata"
    return city


@pytest.fixture
def mock_flight(mock_city, mock_city_bom):
    """Mock Flight entity."""
    flight = MagicMock()
    flight.id = uuid.UUID("33333333-3333-3333-3333-333333333333")
    flight.flight_number = "6E123"
    flight.origin_city_code = mock_city.code
    flight.dest_city_code = mock_city_bom.code
    flight.origin_city = mock_city
    flight.dest_city = mock_city_bom
    flight.duration_minutes = 135
    flight.cost_per_seat = 4500.00
    return flight


@pytest.fixture
def mock_flight_instance(mock_flight):
    """Mock FlightInstance entity (departure in future, timezone-aware for booking checks)."""
    from datetime import timezone
    fi = MagicMock()
    fi.id = uuid.UUID("44444444-4444-4444-4444-444444444444")
    fi.flight_id = mock_flight.id
    fi.flight = mock_flight
    fi.flight_date = date.today() + timedelta(days=7)
    now_utc = datetime.now(timezone.utc)
    fi.departure_time = now_utc + timedelta(days=7, hours=2)
    fi.arrival_time = now_utc + timedelta(days=7, hours=4)
    fi.seats_available = 50
    fi.seats_total = 180
    fi.base_price_per_seat = 4500.00
    fi.status = "ACTIVE"
    return fi


@pytest.fixture
def mock_user():
    """Mock User entity."""
    user = MagicMock()
    user.id = uuid.UUID("55555555-5555-5555-5555-555555555555")
    user.username = "testuser"
    user.email = "test@example.com"
    user.full_name = "Test User"
    return user


@pytest.fixture
def mock_booking(mock_user):
    """Mock Booking entity."""
    booking = MagicMock()
    booking.id = uuid.UUID("66666666-6666-6666-6666-666666666666")
    booking.user_id = mock_user.id
    booking.booking_reference = "IN6EABC123"
    booking.status = "CONFIRMED"
    booking.total_amount = 9000.00
    booking.num_seats = 2
    booking.expires_at = datetime.utcnow() + timedelta(minutes=15)
    booking.segments = []
    return booking


@pytest.fixture
def mock_route(mock_flight_instance, mock_flight):
    """Single route dict as returned by FlightRepository.search_routes."""
    fi = mock_flight_instance
    f = mock_flight
    return {
        "route_id": str(fi.id),
        "segments": [
            {
                "flight_instance_id": str(fi.id),
                "flight_id": str(fi.flight_id),
                "flight_number": f.flight_number,
                "origin_city_code": f.origin_city_code,
                "dest_city_code": f.dest_city_code,
                "departure_time": fi.departure_time,
                "arrival_time": fi.arrival_time,
                "price_per_seat": float(fi.base_price_per_seat),
                "seats_available": fi.seats_available,
            }
        ],
        "num_segments": 1,
        "total_price": float(fi.base_price_per_seat) * 1,
        "total_duration_minutes": f.duration_minutes,
    }


# ----- App and client -----


@pytest.fixture
def client():
    """TestClient for the FastAPI app (no overrides)."""
    return TestClient(app)


@pytest.fixture
def client_with_auth(mock_user):
    """TestClient with get_current_user_id overridden to return mock user id."""
    def _get_user():
        return mock_user.id

    app.dependency_overrides[get_current_user_id] = _get_user
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_current_user_id, None)


@pytest.fixture
def auth_headers(mock_user):
    """Headers with Bearer token = user id for booking endpoints."""
    return {"Authorization": f"Bearer {mock_user.id}"}
