"""Redis cache for route search: top 10 cheapest and fastest per search."""
import json
import logging
from datetime import date, datetime
from typing import Any, List, Optional, Tuple

logger = logging.getLogger(__name__)

ROUTE_CACHE_PREFIX = "route_search"
VERSION_KEY = "route_search:version"
PUBLISHED_SET_KEY = "route_search:published"
ACCESS_ZSET_KEY = "route_search:access"
INVALIDATED_SET_KEY = "route_search:refresh:invalidated"

# When invalidating (e.g. flight ingest), keys are expired after this many seconds instead of hard-deleted.
INVALIDATE_EXPIRE_SECONDS = 30

# Key format: route_search:v{version}:{origin}:{dest}:{date}:{num_seats}:{max_hops}:{sort_by}
# Spec format (no version): origin|dest|date|num_seats|max_hops|sort_by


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


def _spec_string(origin: str, dest: str, date_str: str, num_seats: int, max_hops: int, sort_by: str) -> str:
    """Canonical spec string for tracking (no version)."""
    return f"{origin}|{dest}|{date_str}|{num_seats}|{max_hops}|{sort_by}"


def _parse_spec(spec: str) -> Optional[Tuple[str, str, date, int, int, str]]:
    """Parse spec string to (origin, dest, flight_date, num_seats, max_hops, sort_by). Returns None if invalid."""
    try:
        parts = spec.split("|")
        if len(parts) != 6:
            return None
        origin, dest, date_str, num_seats_s, max_hops_s, sort_by = parts
        flight_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        num_seats = int(num_seats_s)
        max_hops = int(max_hops_s)
        if sort_by not in ("cheapest", "fastest"):
            return None
        return (origin.upper(), dest.upper(), flight_date, num_seats, max_hops, sort_by)
    except (ValueError, TypeError):
        return None


def _parse_cache_key(key: str) -> Optional[str]:
    """Extract spec string from cache key. Key: route_search:v{version}:{origin}:{dest}:{date}:{num_seats}:{max_hops}:{sort_by}."""
    try:
        if not key.startswith(ROUTE_CACHE_PREFIX + ":"):
            return None
        parts = key.split(":")
        if len(parts) < 8:
            return None
        # parts[0]=prefix, [1]=vN, [2]=origin, [3]=dest, [4]=date, [5]=num_seats, [6]=max_hops, [7]=sort_by
        origin, dest, date_str, num_seats, max_hops, sort_by = parts[2], parts[3], parts[4], parts[5], parts[6], parts[7]
        return _spec_string(origin, dest, date_str, num_seats, max_hops, sort_by)
    except (IndexError, TypeError):
        return None


class RedisRouteCache:
    """
    Cache for route search results. Stores top 10 cheapest and top 10 fastest per (origin, dest, date, num_seats, max_hops).
    On flight ingest use invalidate_for_flight() to clear only affected entries; use invalidate() for full flush.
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

    def _scan_keys_matching(self, pattern: str) -> List[str]:
        """Scan for keys matching pattern; return list of key names."""
        try:
            return list(self._redis.scan_iter(match=pattern, count=100))
        except Exception as e:
            logger.warning("route_search scan by pattern %s failed: %s", pattern, e)
            return []

    def _expire_keys_matching(self, pattern: str, expire_seconds: int) -> int:
        """Scan for keys matching pattern and set expiry (soft invalidation). Returns number of keys expired."""
        count = 0
        try:
            for key in self._redis.scan_iter(match=pattern, count=100):
                self._redis.expire(key, expire_seconds)
                count += 1
        except Exception as e:
            logger.warning("route_search expire by pattern %s failed: %s", pattern, e)
        return count

    def _record_invalidated_specs(self, keys: List[str]) -> None:
        """Add spec strings for given cache keys to the invalidated set (for prioritized refresh)."""
        if not self._redis or not keys:
            return
        try:
            for key in keys:
                spec = _parse_cache_key(key)
                if spec:
                    self._redis.sadd(INVALIDATED_SET_KEY, spec)
        except Exception as e:
            logger.warning("route_search record invalidated specs failed: %s", e)

    def invalidate_for_flight(
        self,
        origin_code: str,
        dest_code: str,
        flight_dates: List[date],
    ) -> int:
        """
        Invalidate only cache entries that could be affected by this flight.
        Keys are expired (soft invalidation) rather than hard-deleted; expiry is INVALIDATE_EXPIRE_SECONDS.
        Records affected specs in refresh:invalidated for prioritized re-warm.
        - Direct: (origin, dest, date) for each instance date.
        - Multi-hop: (origin, *, date) and (*, dest, date) so any route using
          this segment is invalidated.
        Returns total number of keys expired.
        """
        if not self._redis or not flight_dates:
            return 0
        origin_code = origin_code.upper()
        dest_code = dest_code.upper()
        all_keys_to_expire: List[str] = []
        for d in flight_dates:
            date_str = d.isoformat()
            p_direct = f"{ROUTE_CACHE_PREFIX}:v*:{origin_code}:{dest_code}:{date_str}:*"
            p_origin = f"{ROUTE_CACHE_PREFIX}:v*:{origin_code}:*:{date_str}:*"
            p_dest = f"{ROUTE_CACHE_PREFIX}:v*:*:{dest_code}:{date_str}:*"
            for pattern in (p_direct, p_origin, p_dest):
                all_keys_to_expire.extend(self._scan_keys_matching(pattern))
        # Dedupe (same key can match multiple patterns)
        all_keys_to_expire = list(dict.fromkeys(all_keys_to_expire))
        self._record_invalidated_specs(all_keys_to_expire)
        total_expired = 0
        for key in all_keys_to_expire:
            try:
                self._redis.expire(key, INVALIDATE_EXPIRE_SECONDS)
                total_expired += 1
            except Exception as e:
                logger.warning("route_search expire key %s failed: %s", key, e)
        if total_expired:
            logger.info(
                "route_search invalidate_for_flight %s->%s dates=%s expired %s keys",
                origin_code,
                dest_code,
                [d.isoformat() for d in flight_dates],
                total_expired,
            )
        return total_expired

    def get_route_search(
        self,
        origin_code: str,
        dest_code: str,
        flight_date: date,
        num_seats: int,
        max_hops: int,
        sort_by: str,
    ) -> Optional[List[dict]]:
        """Return cached top 10 routes for this search, or None if miss. On hit, records access for hot-stale priority."""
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
            spec = _spec_string(
                origin_code.upper(),
                dest_code.upper(),
                flight_date.isoformat(),
                num_seats,
                max_hops,
                sort_by,
            )
            try:
                self._redis.zincrby(ACCESS_ZSET_KEY, 1, spec)
            except Exception:
                pass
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
        """Cache top 10 routes for this search and add spec to published set for refresh tracking."""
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
            # Set key with expiry (ttl_seconds) so entries expire automatically
            self._redis.setex(key, self._ttl, _serialize_routes(routes))
            spec = _spec_string(
                origin_code.upper(),
                dest_code.upper(),
                flight_date.isoformat(),
                num_seats,
                max_hops,
                sort_by,
            )
            self._redis.sadd(PUBLISHED_SET_KEY, spec)
            self._redis.zadd(ACCESS_ZSET_KEY, {spec: 0})
        except Exception as e:
            logger.warning("route_search cache set failed: %s", e)

    def get_refresh_specs(
        self,
        limit_invalidated: int = 500,
        limit_hot_stale: int = 200,
    ) -> List[Tuple[str, str, date, int, int]]:
        """
        Return prioritized list of (origin_code, dest_code, flight_date, num_seats, max_hops) to refresh.
        Priority 1: specs that were invalidated (e.g. by flight ingest).
        Priority 2: published specs that are stale and most frequently accessed.
        Each tuple is unique; caller can map to SearchSpec for FlightSearchRefreshService.
        """
        if not self._redis:
            return []
        out: List[Tuple[str, str, date, int, int]] = []
        seen_5: set = set()

        def add_if_new(parsed: Optional[Tuple[str, str, date, int, int, str]]) -> None:
            if not parsed:
                return
            five = (parsed[0], parsed[1], parsed[2], parsed[3], parsed[4])
            if five not in seen_5:
                seen_5.add(five)
                out.append(five)

        try:
            # Priority 1: drain invalidated set (remove specs we take so we don't re-queue forever)
            invalidated = list(self._redis.smembers(INVALIDATED_SET_KEY))
            for spec in invalidated:
                if len(out) >= limit_invalidated:
                    break
                add_if_new(_parse_spec(spec))
            for spec in invalidated:
                parsed = _parse_spec(spec)
                if parsed:
                    five = (parsed[0], parsed[1], parsed[2], parsed[3], parsed[4])
                    if five in seen_5:
                        self._redis.srem(INVALIDATED_SET_KEY, spec)

            # Priority 2: published specs that are stale, ordered by access count descending
            published = self._redis.smembers(PUBLISHED_SET_KEY)
            stale_with_score: List[Tuple[float, str]] = []
            for spec in published:
                parsed = _parse_spec(spec)
                if not parsed:
                    continue
                origin, dest, _, num_seats, max_hops, sort_by = parsed
                flight_date = parsed[2]
                if self.get_route_search(origin, dest, flight_date, num_seats, max_hops, sort_by) is not None:
                    continue
                score = self._redis.zscore(ACCESS_ZSET_KEY, spec)
                stale_with_score.append((float(score or 0), spec))
            stale_with_score.sort(key=lambda x: -x[0])
            for _, spec in stale_with_score[:limit_hot_stale]:
                add_if_new(_parse_spec(spec))
                if len(out) >= limit_invalidated + limit_hot_stale:
                    break
        except Exception as e:
            logger.warning("route_search get_refresh_specs failed: %s", e)
        return out
