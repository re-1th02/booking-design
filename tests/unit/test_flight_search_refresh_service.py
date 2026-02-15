"""Unit tests for FlightSearchRefreshService and SearchSpec."""
from datetime import date, timedelta
from unittest.mock import MagicMock, patch
import pytest
from services.flight_search_refresh_service import (
    FlightSearchRefreshService,
    SearchSpec,
)


@pytest.fixture
def mock_db():
    return MagicMock()


@pytest.fixture
def mock_route_cache():
    c = MagicMock()
    c.is_available = True
    return c


@pytest.fixture
def search_spec():
    return SearchSpec(
        origin_code="DEL",
        dest_code="BOM",
        flight_date=date.today() + timedelta(days=7),
        num_seats=1,
        max_hops=3,
    )


class TestSearchSpec:
    def test_search_spec_defaults(self):
        spec = SearchSpec(origin_code="A", dest_code="B", flight_date=date.today())
        assert spec.origin_code == "A"
        assert spec.dest_code == "B"
        assert spec.num_seats == 1
        assert spec.max_hops == 3

    def test_search_spec_custom_seats_and_hops(self):
        spec = SearchSpec(
            origin_code="DEL",
            dest_code="BOM",
            flight_date=date.today(),
            num_seats=2,
            max_hops=4,
        )
        assert spec.num_seats == 2
        assert spec.max_hops == 4


class TestFlightSearchRefreshServiceRefreshPrioritized:
    def test_refresh_prioritized_returns_zeros_when_cache_unavailable(self, mock_db):
        cache = MagicMock()
        cache.is_available = False
        service = FlightSearchRefreshService(mock_db, route_cache=cache)
        result = service.refresh_prioritized(limit_invalidated=500, limit_hot_stale=200)
        assert result == {"refreshed": 0, "errors": 0, "skipped": 0, "specs_fetched": 0}
        cache.get_refresh_specs.assert_not_called()

    def test_refresh_prioritized_calls_get_refresh_specs_and_refresh_searches(
        self, mock_db, mock_route_cache
    ):
        mock_route_cache.get_refresh_specs.return_value = [
            ("DEL", "BOM", date.today(), 1, 3),
        ]
        mock_repo = MagicMock()
        mock_repo.search_routes.return_value = []

        with patch(
            "repositories.flight_repository.FlightRepository",
            return_value=mock_repo,
        ):
            service = FlightSearchRefreshService(mock_db, route_cache=mock_route_cache)
            result = service.refresh_prioritized(limit_invalidated=10, limit_hot_stale=5)

        mock_route_cache.get_refresh_specs.assert_called_once_with(
            limit_invalidated=10,
            limit_hot_stale=5,
        )
        assert result["specs_fetched"] == 1
        assert "refreshed" in result
        assert "errors" in result
        assert "skipped" in result


class TestFlightSearchRefreshServiceRefreshSearches:
    def test_refresh_searches_returns_zeros_when_cache_unavailable(self, mock_db, search_spec):
        cache = MagicMock()
        cache.is_available = False
        service = FlightSearchRefreshService(mock_db, route_cache=cache)
        result = service.refresh_searches([search_spec])
        assert result == {"refreshed": 0, "errors": 0, "skipped": 1}

    def test_refresh_searches_calls_repo_and_cache_per_spec(self, mock_db, mock_route_cache, search_spec):
        mock_repo = MagicMock()
        mock_repo.search_routes.return_value = []

        with patch(
            "repositories.flight_repository.FlightRepository",
            return_value=mock_repo,
        ):
            service = FlightSearchRefreshService(mock_db, route_cache=mock_route_cache)
            result = service.refresh_searches([search_spec])

        assert result["refreshed"] == 1
        assert result["errors"] == 0
        # search_routes called for cheapest and fastest
        assert mock_repo.search_routes.call_count == 2
        mock_route_cache.set_route_search.assert_called()
        assert mock_route_cache.set_route_search.call_count == 2

    def test_refresh_searches_increments_errors_on_repo_exception(
        self, mock_db, mock_route_cache, search_spec
    ):
        mock_repo = MagicMock()
        mock_repo.search_routes.side_effect = RuntimeError("db error")

        with patch(
            "repositories.flight_repository.FlightRepository",
            return_value=mock_repo,
        ):
            service = FlightSearchRefreshService(mock_db, route_cache=mock_route_cache)
            result = service.refresh_searches([search_spec])

        assert result["refreshed"] == 0
        assert result["errors"] == 1

    def test_refresh_searches_batches_multiple_specs(self, mock_db, mock_route_cache):
        specs = [
            SearchSpec("A", "B", date.today(), 1, 3),
            SearchSpec("C", "D", date.today(), 1, 3),
        ]
        mock_repo = MagicMock()
        mock_repo.search_routes.return_value = []

        with patch(
            "repositories.flight_repository.FlightRepository",
            return_value=mock_repo,
        ):
            service = FlightSearchRefreshService(
                mock_db, route_cache=mock_route_cache, batch_size=2
            )
            result = service.refresh_searches(specs)

        assert result["refreshed"] == 2
        assert mock_repo.search_routes.call_count == 4  # 2 specs * 2 sort_by


class TestFlightSearchRefreshServiceRefreshBatch:
    def test_refresh_batch_returns_true_per_successful_spec(
        self, mock_db, mock_route_cache, search_spec
    ):
        mock_repo = MagicMock()
        mock_repo.search_routes.return_value = []

        with patch(
            "repositories.flight_repository.FlightRepository",
            return_value=mock_repo,
        ):
            service = FlightSearchRefreshService(mock_db, route_cache=mock_route_cache)
            results = service._refresh_batch([search_spec], mock_repo)

        assert results == [True]
        mock_route_cache.set_route_search.assert_called()

    def test_refresh_batch_returns_false_on_exception(
        self, mock_db, mock_route_cache, search_spec
    ):
        mock_repo = MagicMock()
        mock_repo.search_routes.side_effect = RuntimeError("fail")

        with patch(
            "repositories.flight_repository.FlightRepository",
            return_value=mock_repo,
        ):
            service = FlightSearchRefreshService(mock_db, route_cache=mock_route_cache)
            results = service._refresh_batch([search_spec], mock_repo)

        assert results == [False]
