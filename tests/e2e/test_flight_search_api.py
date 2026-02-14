"""E2E: flight search API with mocked repository."""
from datetime import date, timedelta
from unittest.mock import MagicMock, patch
import pytest
from fastapi.testclient import TestClient
from main import app


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def future_date():
    return (date.today() + timedelta(days=14)).strftime("%Y-%m-%d")


@pytest.fixture
def mock_route():
    return {
        "route_id": "44444444-4444-4444-4444-444444444444",
        "segments": [
            {
                "flight_instance_id": "44444444-4444-4444-4444-444444444444",
                "flight_id": "33333333-3333-3333-3333-333333333333",
                "flight_number": "6E123",
                "origin_city_code": "DEL",
                "dest_city_code": "BOM",
                "departure_time": "2026-03-01T08:30:00",
                "arrival_time": "2026-03-01T10:45:00",
                "price_per_seat": 4500.0,
                "seats_available": 50,
            }
        ],
        "num_segments": 1,
        "total_price": 4500.0,
        "total_duration_minutes": 135,
    }


def test_search_flights_success(client: TestClient, future_date, mock_route):
    """Search returns 200 and routes when repo returns data."""
    mock_repo = MagicMock()
    mock_city = MagicMock()
    mock_city.id = "11111111-1111-1111-1111-111111111111"
    mock_city_bom = MagicMock()
    mock_city_bom.id = "22222222-2222-2222-2222-222222222222"
    mock_repo.get_city_by_code.side_effect = lambda c: (
        mock_city if c == "DEL" else (mock_city_bom if c == "BOM" else None)
    )
    mock_repo.search_routes.return_value = [mock_route]

    with patch(
        "services.flight_search_service.FlightRepository",
        return_value=mock_repo,
    ):
        response = client.get(
            "/api/v1/flights/search",
            params={
                "origin": "DEL",
                "destination": "BOM",
                "date": future_date,
                "num_seats": 1,
                "max_hops": 3,
            },
        )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["data"]["total_routes"] == 1
    assert len(data["data"]["routes"]) == 1
    assert data["data"]["routes"][0]["segments"][0]["flight_number"] == "6E123"
    assert "search_time_ms" in data["meta"]


def test_search_flights_404_when_origin_city_not_found(client: TestClient, future_date):
    """Search returns 404 when origin city does not exist."""
    mock_repo = MagicMock()
    mock_repo.get_city_by_code.return_value = None

    with patch(
        "services.flight_search_service.FlightRepository",
        return_value=mock_repo,
    ):
        response = client.get(
            "/api/v1/flights/search",
            params={
                "origin": "XXX",
                "destination": "BOM",
                "date": future_date,
            },
        )

    assert response.status_code == 404
    assert "XXX" in response.json().get("detail", "")


def test_search_flights_400_on_invalid_date(client: TestClient):
    """Search returns 400 for past date."""
    past = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    mock_repo = MagicMock()
    mock_city = MagicMock()
    mock_city.id = "11111111-1111-1111-1111-111111111111"
    mock_city_bom = MagicMock()
    mock_city_bom.id = "22222222-2222-2222-2222-222222222222"
    mock_repo.get_city_by_code.side_effect = lambda c: (
        mock_city if c == "DEL" else (mock_city_bom if c == "BOM" else None)
    )

    with patch(
        "services.flight_search_service.FlightRepository",
        return_value=mock_repo,
    ):
        response = client.get(
            "/api/v1/flights/search",
            params={
                "origin": "DEL",
                "destination": "BOM",
                "date": past,
            },
        )

    assert response.status_code == 400
    assert "date" in response.json().get("detail", "").lower() or "future" in response.json().get("detail", "").lower()
