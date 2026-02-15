"""Unit tests for FlightSearchService with mocked FlightRepository."""
from datetime import date, timedelta
from unittest.mock import MagicMock, patch
import pytest
from utils.errors import CityNotFoundError
from services.flight_search_service import FlightSearchService


@pytest.fixture
def mock_db():
    return None  # not used when repo is mocked


@pytest.fixture
def future_date():
    return (date.today() + timedelta(days=14)).strftime("%Y-%m-%d")


class TestFlightSearchService:
    def test_search_flights_returns_routes_sorted_by_price(
        self, mock_city, mock_city_bom, mock_route, future_date
    ):
        mock_repo = MagicMock()
        mock_repo.get_city_by_code.side_effect = lambda c: (
            mock_city if c == "DEL" else (mock_city_bom if c == "BOM" else None)
        )
        mock_repo.search_routes.return_value = [mock_route]
        # Cache miss so service hits the repo
        mock_cache = MagicMock()
        mock_cache.is_available = True
        mock_cache.get_route_search.return_value = None

        with patch(
            "services.flight_search_service.FlightRepository",
            return_value=mock_repo,
        ):
            service = FlightSearchService(mock_db, route_cache=mock_cache)
            result = service.search_flights(
                origin="DEL",
                destination="BOM",
                flight_date=future_date,
                num_seats=1,
                max_hops=3,
            )

        assert result["total_routes"] == 1
        assert len(result["routes"]) == 1
        assert result["routes"][0]["route_id"] == str(mock_route["route_id"])
        assert result["max_hops_searched"] == 3
        mock_repo.get_city_by_code.assert_any_call("DEL")
        mock_repo.get_city_by_code.assert_any_call("BOM")
        mock_repo.search_routes.assert_called_once()
        call_kw = mock_repo.search_routes.call_args[1]
        assert call_kw["origin_code"] == "DEL"
        assert call_kw["dest_code"] == "BOM"
        assert call_kw["num_seats"] == 1
        assert call_kw["max_hops"] == 3
        assert result["sort_by"] == "cheapest"

    def test_search_flights_raises_on_invalid_origin_code(self, future_date):
        with patch(
            "services.flight_search_service.FlightRepository"
        ):
            service = FlightSearchService(None)
            with pytest.raises(ValueError, match="Invalid origin code"):
                service.search_flights(
                    origin="XX",
                    destination="BOM",
                    flight_date=future_date,
                )

    def test_search_flights_raises_on_invalid_dest_code(self, mock_city, future_date):
        """Raises CityNotFoundError when destination code is valid IATA but city not in DB."""
        mock_repo = MagicMock()
        mock_repo.get_city_by_code.side_effect = lambda c: mock_city if c == "DEL" else None

        with patch(
            "services.flight_search_service.FlightRepository",
            return_value=mock_repo,
        ):
            service = FlightSearchService(None)
            with pytest.raises(CityNotFoundError):
                service.search_flights(
                    origin="DEL",
                    destination="XXX",  # valid 3-letter IATA; mock returns None -> city not found
                    flight_date=future_date,
                )

    def test_search_flights_raises_on_past_date(self, mock_city, mock_city_bom):
        past = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
        mock_repo = MagicMock()
        mock_repo.get_city_by_code.side_effect = lambda c: (
            mock_city if c == "DEL" else (mock_city_bom if c == "BOM" else None)
        )

        with patch(
            "services.flight_search_service.FlightRepository",
            return_value=mock_repo,
        ):
            service = FlightSearchService(None)
            with pytest.raises(ValueError, match="Date must be today or future"):
                service.search_flights(
                    origin="DEL",
                    destination="BOM",
                    flight_date=past,
                )

    def test_search_flights_raises_on_invalid_num_seats(
        self, mock_city, mock_city_bom, future_date
    ):
        mock_repo = MagicMock()
        mock_repo.get_city_by_code.side_effect = lambda c: (
            mock_city if c == "DEL" else (mock_city_bom if c == "BOM" else None)
        )

        with patch(
            "services.flight_search_service.FlightRepository",
            return_value=mock_repo,
        ):
            service = FlightSearchService(None)
            with pytest.raises(ValueError, match="num_seats"):
                service.search_flights(
                    origin="DEL",
                    destination="BOM",
                    flight_date=future_date,
                    num_seats=0,
                )

    def test_search_flights_sort_by_fastest_orders_by_duration_then_price(
        self, mock_city, mock_city_bom, future_date
    ):
        """With sort_by=fastest, repo returns routes ordered by duration then price; order preserved."""
        slow_cheap = {"route_id": "a", "total_price": 100.0, "total_duration_minutes": 300}
        fast_expensive = {"route_id": "b", "total_price": 200.0, "total_duration_minutes": 90}
        mock_repo = MagicMock()
        mock_repo.get_city_by_code.side_effect = lambda c: (
            mock_city if c == "DEL" else (mock_city_bom if c == "BOM" else None)
        )
        # Repo returns already sorted (fastest first) when sort_by=fastest
        mock_repo.search_routes.return_value = [fast_expensive, slow_cheap]
        # Cache miss so service hits the repo
        mock_cache = MagicMock()
        mock_cache.is_available = True
        mock_cache.get_route_search.return_value = None

        with patch(
            "services.flight_search_service.FlightRepository",
            return_value=mock_repo,
        ):
            service = FlightSearchService(mock_db, route_cache=mock_cache)
            result = service.search_flights(
                origin="DEL",
                destination="BOM",
                flight_date=future_date,
                num_seats=1,
                max_hops=3,
                sort_by="fastest",
            )

        assert result["sort_by"] == "fastest"
        assert [r["route_id"] for r in result["routes"]] == ["b", "a"]
        mock_repo.search_routes.assert_called_once()
        assert mock_repo.search_routes.call_args[1]["sort_by"] == "fastest"

    def test_search_flights_raises_on_invalid_sort_by(
        self, mock_city, mock_city_bom, future_date
    ):
        mock_repo = MagicMock()
        mock_repo.get_city_by_code.side_effect = lambda c: (
            mock_city if c == "DEL" else (mock_city_bom if c == "BOM" else None)
        )
        with patch(
            "services.flight_search_service.FlightRepository",
            return_value=mock_repo,
        ):
            service = FlightSearchService(mock_db)
            with pytest.raises(ValueError, match="sort_by"):
                service.search_flights(
                    origin="DEL",
                    destination="BOM",
                    flight_date=future_date,
                    sort_by="invalid",
                )
