"""Scalable cache refresh: warm route search cache for a list of searches."""
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date
from typing import List

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


@dataclass
class SearchSpec:
    """One route search to warm."""
    origin_code: str
    dest_code: str
    flight_date: date
    num_seats: int = 1
    max_hops: int = 3


class FlightSearchRefreshService:
    """
    Refreshes (warms) the route search cache for given searches.
    Caches top 10 cheapest and top 10 fastest for each search.
    Scalable: processes searches in configurable batch size, optional parallelism.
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
        Refresh cache for prioritized specs from Redis: first invalidated (by flight ingest),
        then published specs that are stale and most frequently accessed.
        Returns {"refreshed": count, "errors": count, "skipped": count, "specs_fetched": count}.
        """
        if not self._route_cache.is_available:
            return {"refreshed": 0, "errors": 0, "skipped": 0, "specs_fetched": 0}
        specs_tuples = self._route_cache.get_refresh_specs(
            limit_invalidated=limit_invalidated,
            limit_hot_stale=limit_hot_stale,
        )
        specs = [
            SearchSpec(
                origin_code=o,
                dest_code=d,
                flight_date=fd,
                num_seats=ns,
                max_hops=mh,
            )
            for o, d, fd, ns, mh in specs_tuples
        ]
        result = self.refresh_searches(specs)
        result["specs_fetched"] = len(specs)
        return result

    def refresh_searches(self, searches: List[SearchSpec]) -> dict:
        """
        Warm cache for each search (both cheapest and fastest).
        Returns {"refreshed": count, "errors": count, "skipped": count}.
        """
        if not self._route_cache.is_available:
            return {"refreshed": 0, "errors": 0, "skipped": len(searches)}

        refreshed = 0
        errors = 0
        for i in range(0, len(searches), self.batch_size):
            batch = searches[i : i + self.batch_size]
            if self.use_threads and self.max_workers > 1:
                for ok in self._refresh_batch_parallel(batch):
                    if ok:
                        refreshed += 1
                    else:
                        errors += 1
            else:
                for ok in self._refresh_batch(batch):
                    if ok:
                        refreshed += 1
                    else:
                        errors += 1
        return {"refreshed": refreshed, "errors": errors, "skipped": max(0, len(searches) - refreshed - errors)}

    def _refresh_batch(self, batch: List[SearchSpec]) -> List[bool]:
        """Process one batch in the current thread. Yields success per search."""
        from repositories.flight_repository import FlightRepository
        repo = FlightRepository(self._db)
        results = []
        for spec in batch:
            try:
                for sort_by in ("cheapest", "fastest"):
                    routes = repo.search_routes(
                        origin_code=spec.origin_code,
                        dest_code=spec.dest_code,
                        flight_date=spec.flight_date,
                        num_seats=spec.num_seats,
                        max_hops=spec.max_hops,
                        sort_by=sort_by,
                    )
                    self._route_cache.set_route_search(
                        origin_code=spec.origin_code,
                        dest_code=spec.dest_code,
                        flight_date=spec.flight_date,
                        num_seats=spec.num_seats,
                        max_hops=spec.max_hops,
                        sort_by=sort_by,
                        routes=routes,
                    )
                results.append(True)
            except Exception as e:
                logger.warning("cache_refresh failed for %s->%s %s: %s", spec.origin_code, spec.dest_code, spec.flight_date, e)
                results.append(False)
        return results

    def _refresh_one(self, spec: SearchSpec) -> bool:
        """Refresh cache for a single search (for use in thread pool). Uses a new session per thread."""
        from database.connection import SessionLocal
        from repositories.flight_repository import FlightRepository
        db = SessionLocal()
        try:
            repo = FlightRepository(db)
            for sort_by in ("cheapest", "fastest"):
                routes = repo.search_routes(
                    origin_code=spec.origin_code,
                    dest_code=spec.dest_code,
                    flight_date=spec.flight_date,
                    num_seats=spec.num_seats,
                    max_hops=spec.max_hops,
                    sort_by=sort_by,
                )
                self._route_cache.set_route_search(
                    origin_code=spec.origin_code,
                    dest_code=spec.dest_code,
                    flight_date=spec.flight_date,
                    num_seats=spec.num_seats,
                    max_hops=spec.max_hops,
                    sort_by=sort_by,
                    routes=routes,
                )
            return True
        except Exception as e:
            logger.warning("cache_refresh failed for %s->%s %s: %s", spec.origin_code, spec.dest_code, spec.flight_date, e)
            return False
        finally:
            db.close()

    def _refresh_batch_parallel(self, batch: List[SearchSpec]) -> List[bool]:
        """Run batch in thread pool; return list of success per search."""
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = [executor.submit(self._refresh_one, spec) for spec in batch]
            return [f.result() for f in as_completed(futures)]
