"""Redis cache for route search: top 10 cheapest and fastest per search."""
import json
import logging
from datetime import date, datetime
from typing import Any, List, Optional

logger = logging.getLogger(__name__)

ROUTE_CACHE_PREFIX = "route_search"
VERSION_KEY = "route_search:version"


def _serialize_routes(routes: List[dict]) -> str:
    """Make route dicts JSON-serializable (datetime -> ISO string)."""
    out = []
    for r in routes:
        route_copy = {k: v for k, v in r.items() if k != "segments"}
        route_copy["segments"] = []
        for seg in r.get("segments", []):
            seg_copy = dict(seg)
            for key in ("departure_time", "arrival_time"):
                if key in seg_copy and isinstance(seg_copy[key], datetime):
                    seg_copy[key] = seg_copy[key].isoformat()
            route_copy["segments"].append(seg_copy)
        out.append(route_copy)
    return json.dumps(out)


def _deserialize_routes(data: str) -> List[dict]:
    """Parse cached JSON; times remain as ISO strings (API serializes the same)."""
    return json.loads(data)


def _cache_key(origin: str, dest: str, date_str: str, num_seats: int, max_hops: int, sort_by: str, version: int) -> str:
    return f"{ROUTE_CACHE_PREFIX}:v{version}:{origin}:{dest}:{date_str}:{num_seats}:{max_hops}:{sort_by}"


class RedisRouteCache:
    """
    Cache for route search results. Stores top 10 cheapest and top 10 fastest per (origin, dest, date, num_seats, max_hops).
    Invalidate (bump version) on flight ingest so all route caches are logically invalid without deleting keys.
    """

    def __init__(self, redis_client: Optional[Any] = None, redis_url: Optional[str] = None, ttl_seconds: int = 86400):
        self._redis = redis_client
        self._ttl = ttl_seconds
        if redis_client is None and redis_url:
            try:
                import redis
                self._redis = redis.from_url(redis_url, decode_responses=True)
            except Exception as e:
                logger.warning("Redis route cache: could not connect to %s: %s", redis_url, e)
                self._redis = None

    @property
    def is_available(self) -> bool:
        if self._redis is None:
            return False
        try:
            self._redis.ping()
            return True
        except Exception:
            return False

    def _version(self) -> int:
        if not self._redis:
            return 0
        try:
            v = self._redis.get(VERSION_KEY)
            return int(v) if v else 0
        except Exception:
            return 0

    def invalidate(self) -> None:
        """Invalidate all route caches (e.g. after flight ingest). Bumps version so existing keys are never read."""
        if not self._redis:
            return
        try:
            self._redis.incr(VERSION_KEY)
            logger.info("route_search cache invalidated (version bumped)")
        except Exception as e:
            logger.exception("route_search cache invalidate failed: %s", e)

    def get_route_search(
        self,
        origin_code: str,
        dest_code: str,
        flight_date: date,
        num_seats: int,
        max_hops: int,
        sort_by: str,
    ) -> Optional[List[dict]]:
        """Return cached top 10 routes for this search, or None if miss."""
        if not self._redis:
            return None
        try:
            version = self._version()
            key = _cache_key(
                origin_code.upper(),
                dest_code.upper(),
                flight_date.isoformat(),
                num_seats,
                max_hops,
                sort_by,
                version,
            )
            raw = self._redis.get(key)
            if raw is None:
                return None
            return _deserialize_routes(raw)
        except Exception as e:
            logger.warning("route_search cache get failed: %s", e)
            return None

    def set_route_search(
        self,
        origin_code: str,
        dest_code: str,
        flight_date: date,
        num_seats: int,
        max_hops: int,
        sort_by: str,
        routes: List[dict],
    ) -> None:
        """Cache top 10 routes for this search."""
        if not self._redis:
            return
        try:
            version = self._version()
            key = _cache_key(
                origin_code.upper(),
                dest_code.upper(),
                flight_date.isoformat(),
                num_seats,
                max_hops,
                sort_by,
                version,
            )
            self._redis.setex(key, self._ttl, _serialize_routes(routes))
        except Exception as e:
            logger.warning("route_search cache set failed: %s", e)
