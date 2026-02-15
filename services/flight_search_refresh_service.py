"""Cache refresh service: warm route search cache for given or prioritized searches."""
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, List

from sqlalchemy.orm import Session

if TYPE_CHECKING:
    from cache.redis_route_cache import RedisRouteCache
    from repositories.flight_repository import FlightRepository

logger = logging.getLogger(__name__)


@dataclass
class SearchSpec:
    """One route search to warm (origin, dest, date, num_seats, max_hops)."""
    origin_code: str
    dest_code: str
    flight_date: date
    num_seats: int = 1
    max_hops: int = 3


def _warm_spec_with_repo(
    route_cache: "RedisRouteCache",
    repo: "FlightRepository",
    spec: SearchSpec,
) -> None:
    """Fetch routes for both sort orders and write to cache. Caller handles exceptions."""
    for sort_by in ("cheapest", "fastest"):
        routes = repo.search_routes(
            origin_code=spec.origin_code,
            dest_code=spec.dest_code,
            flight_date=spec.flight_date,
            num_seats=spec.num_seats,
            max_hops=spec.max_hops,
            sort_by=sort_by,
        )
        route_cache.set_route_search(
            origin_code=spec.origin_code,
            dest_code=spec.dest_code,
            flight_date=spec.flight_date,
            num_seats=spec.num_seats,
            max_hops=spec.max_hops,
            sort_by=sort_by,
            routes=routes,
        )


class FlightSearchRefreshService:
    """
    Warms the route search cache for given searches (cheapest + fastest per spec).
    Optional: process in batches with thread-pool parallelism.
    """

    def __init__(
        self,
        db: Session,
        route_cache: "RedisRouteCache",
        batch_size: int = 50,
        use_threads: bool = False,
        max_workers: int = 4,
    ):
        self._db = db
        self._route_cache = route_cache
        self.batch_size = batch_size
        self.use_threads = use_threads
        self.max_workers = max_workers

    def refresh_prioritized(
        self,
        limit_invalidated: int = 500,
        limit_hot_stale: int = 200,
    ) -> dict:
        """
        Refresh cache for specs from Redis: invalidated first, then hot-stale by access.
        Returns {"refreshed", "errors", "skipped", "specs_fetched"}.
        """
        if not self._route_cache.is_available:
            return {"refreshed": 0, "errors": 0, "skipped": 0, "specs_fetched": 0}
        specs_tuples = self._route_cache.get_refresh_specs(
            limit_invalidated=limit_invalidated,
            limit_hot_stale=limit_hot_stale,
        )
        specs = [
            SearchSpec(origin_code=o, dest_code=d, flight_date=fd, num_seats=ns, max_hops=mh)
            for o, d, fd, ns, mh in specs_tuples
        ]
        result = self.refresh_searches(specs)
        result["specs_fetched"] = len(specs)
        return result

    def refresh_searches(self, searches: List[SearchSpec]) -> dict:
        """
        Warm cache for each search (cheapest and fastest).
        Returns {"refreshed", "errors", "skipped"}.
        """
        if not self._route_cache.is_available:
            return {"refreshed": 0, "errors": 0, "skipped": len(searches)}

        from repositories.flight_repository import FlightRepository

        refreshed = 0
        errors = 0
        for i in range(0, len(searches), self.batch_size):
            batch = searches[i : i + self.batch_size]
            if self.use_threads and self.max_workers > 1:
                outcomes = self._refresh_batch_parallel(batch)
            else:
                repo = FlightRepository(self._db)
                outcomes = self._refresh_batch(batch, repo)
            for ok in outcomes:
                if ok:
                    refreshed += 1
                else:
                    errors += 1
        skipped = max(0, len(searches) - refreshed - errors)
        return {"refreshed": refreshed, "errors": errors, "skipped": skipped}

    def _refresh_batch(
        self, batch: List[SearchSpec], repo: "FlightRepository"
    ) -> List[bool]:
        """Process one batch in the current thread. Returns one bool per search."""
        results = []
        for spec in batch:
            try:
                _warm_spec_with_repo(self._route_cache, repo, spec)
                results.append(True)
            except Exception as e:
                logger.warning(
                    "cache_refresh failed for %s->%s %s: %s",
                    spec.origin_code, spec.dest_code, spec.flight_date, e,
                )
                results.append(False)
        return results

    def _refresh_one(self, spec: SearchSpec) -> bool:
        """Refresh one spec using a new DB session (for thread pool)."""
        from database.connection import SessionLocal
        from repositories.flight_repository import FlightRepository
        db = SessionLocal()
        try:
            repo = FlightRepository(db)
            _warm_spec_with_repo(self._route_cache, repo, spec)
            return True
        except Exception as e:
            logger.warning(
                "cache_refresh failed for %s->%s %s: %s",
                spec.origin_code, spec.dest_code, spec.flight_date, e,
            )
            return False
        finally:
            db.close()

    def _refresh_batch_parallel(self, batch: List[SearchSpec]) -> List[bool]:
        """Run batch in thread pool; one bool per search."""
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = [executor.submit(self._refresh_one, spec) for spec in batch]
            return [f.result() for f in as_completed(futures)]
