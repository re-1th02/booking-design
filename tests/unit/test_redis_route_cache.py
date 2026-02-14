"""Unit tests for cache.redis_route_cache: every function and edge cases (expire, invalidate)."""
from datetime import date, datetime
from unittest.mock import MagicMock, patch
import pytest

from cache.redis_route_cache import (
    ROUTE_CACHE_PREFIX,
    VERSION_KEY,
    PUBLISHED_SET_KEY,
    ACCESS_ZSET_KEY,
    INVALIDATED_SET_KEY,
    INVALIDATE_EXPIRE_SECONDS,
    _serialize_routes,
    _deserialize_routes,
    _cache_key,
    _spec_string,
    _parse_spec,
    _parse_cache_key,
    RedisRouteCache,
)


# ----- Module-level helpers -----


class TestSerializeRoutes:
    def test_serialize_empty_list(self):
        assert _serialize_routes([]) == "[]"

    def test_serialize_routes_with_datetime_segments(self):
        dt = datetime(2025, 2, 14, 10, 30, 0)
        routes = [
            {
                "route_id": "r1",
                "segments": [
                    {"departure_time": dt, "arrival_time": dt, "flight_number": "6E123"},
                ],
            }
        ]
        out = _serialize_routes(routes)
        data = __import__("json").loads(out)
        assert data[0]["segments"][0]["departure_time"] == "2025-02-14T10:30:00"
        assert data[0]["segments"][0]["arrival_time"] == "2025-02-14T10:30:00"

    def test_serialize_skips_segments_key_for_copy(self):
        routes = [{"route_id": "r1", "segments": [{"x": 1}], "extra": "ok"}]
        out = _serialize_routes(routes)
        data = __import__("json").loads(out)
        assert "extra" in data[0]
        assert data[0]["segments"] == [{"x": 1}]

    def test_serialize_segment_without_datetime_keys(self):
        routes = [{"route_id": "r1", "segments": [{"flight_number": "6E123"}]}]
        out = _serialize_routes(routes)
        data = __import__("json").loads(out)
        assert data[0]["segments"][0]["flight_number"] == "6E123"


class TestDeserializeRoutes:
    def test_deserialize_empty_array(self):
        assert _deserialize_routes("[]") == []

    def test_deserialize_returns_list_of_dicts(self):
        raw = '[{"route_id":"r1","segments":[{"departure_time":"2025-02-14T10:30:00"}]}]'
        out = _deserialize_routes(raw)
        assert len(out) == 1
        assert out[0]["route_id"] == "r1"
        assert out[0]["segments"][0]["departure_time"] == "2025-02-14T10:30:00"


class TestCacheKey:
    def test_cache_key_format(self):
        key = _cache_key("DEL", "BOM", "2025-02-14", 2, 3, "cheapest", 1)
        assert key == "route_search:v1:DEL:BOM:2025-02-14:2:3:cheapest"

    def test_cache_key_fastest(self):
        key = _cache_key("JFK", "LAX", "2025-03-01", 1, 2, "fastest", 0)
        assert key == "route_search:v0:JFK:LAX:2025-03-01:1:2:fastest"


class TestSpecString:
    def test_spec_string_format(self):
        s = _spec_string("DEL", "BOM", "2025-02-14", 2, 3, "cheapest")
        assert s == "DEL|BOM|2025-02-14|2|3|cheapest"


class TestParseSpec:
    def test_parse_spec_valid_cheapest(self):
        parsed = _parse_spec("DEL|BOM|2025-02-14|2|3|cheapest")
        assert parsed == ("DEL", "BOM", date(2025, 2, 14), 2, 3, "cheapest")

    def test_parse_spec_valid_fastest(self):
        parsed = _parse_spec("jfk|lax|2025-03-01|1|2|fastest")
        assert parsed == ("JFK", "LAX", date(2025, 3, 1), 1, 2, "fastest")

    def test_parse_spec_invalid_sort_by_returns_none(self):
        assert _parse_spec("DEL|BOM|2025-02-14|2|3|best") is None

    def test_parse_spec_wrong_part_count_returns_none(self):
        assert _parse_spec("DEL|BOM|2025-02-14|2|3") is None
        assert _parse_spec("DEL|BOM|2025-02-14|2|3|cheapest|extra") is None

    def test_parse_spec_invalid_date_returns_none(self):
        assert _parse_spec("DEL|BOM|not-a-date|2|3|cheapest") is None

    def test_parse_spec_invalid_num_seats_returns_none(self):
        assert _parse_spec("DEL|BOM|2025-02-14|two|3|cheapest") is None

    def test_parse_spec_invalid_max_hops_returns_none(self):
        assert _parse_spec("DEL|BOM|2025-02-14|2|x|cheapest") is None

    def test_parse_spec_none_raises(self):
        with pytest.raises((TypeError, AttributeError)):
            _parse_spec(None)


class TestParseCacheKey:
    def test_parse_cache_key_valid(self):
        key = "route_search:v1:DEL:BOM:2025-02-14:2:3:cheapest"
        assert _parse_cache_key(key) == "DEL|BOM|2025-02-14|2|3|cheapest"

    def test_parse_cache_key_wrong_prefix_returns_none(self):
        assert _parse_cache_key("other:v1:DEL:BOM:2025-02-14:2:3:cheapest") is None

    def test_parse_cache_key_too_few_parts_returns_none(self):
        assert _parse_cache_key("route_search:v1:DEL:BOM:2025-02-14") is None

    def test_parse_cache_key_empty_returns_none(self):
        assert _parse_cache_key("") is None


# ----- RedisRouteCache: init, is_available, _version, invalidate -----


@pytest.fixture
def mock_redis():
    r = MagicMock()
    r.ping.return_value = True
    r.get.return_value = "1"
    r.incr.return_value = 2
    r.setex = MagicMock()
    r.sadd = MagicMock()
    r.zadd = MagicMock()
    r.zincrby = MagicMock()
    r.zscore = MagicMock(return_value=0.0)
    r.smembers = MagicMock(return_value=set())
    r.scan_iter = MagicMock(return_value=iter([]))
    r.srem = MagicMock()
    return r


class TestRedisRouteCacheInit:
    def test_init_with_client(self, mock_redis):
        cache = RedisRouteCache(redis_client=mock_redis, ttl_seconds=3600)
        assert cache._redis is mock_redis
        assert cache._ttl == 3600

    def test_init_with_url_connects(self):
        mock_client = MagicMock()
        with patch("redis.from_url", return_value=mock_client) as mock_from_url:
            cache = RedisRouteCache(redis_url="redis://localhost:6379/0")
            assert cache._redis is mock_client
            mock_from_url.assert_called_once_with(
                "redis://localhost:6379/0", decode_responses=True
            )

    def test_init_with_url_connection_failure_sets_none(self):
        with patch("redis.from_url", side_effect=ConnectionError("refused")):
            cache = RedisRouteCache(redis_url="redis://localhost:6379/0")
            assert cache._redis is None

    def test_init_no_client_no_url(self):
        cache = RedisRouteCache()
        assert cache._redis is None


class TestRedisRouteCacheIsAvailable:
    def test_is_available_true_when_ping_ok(self, mock_redis):
        cache = RedisRouteCache(redis_client=mock_redis)
        assert cache.is_available is True
        mock_redis.ping.assert_called_once()

    def test_is_available_false_when_redis_none(self):
        cache = RedisRouteCache()
        assert cache.is_available is False

    def test_is_available_false_when_ping_raises(self, mock_redis):
        mock_redis.ping.side_effect = ConnectionError("down")
        cache = RedisRouteCache(redis_client=mock_redis)
        assert cache.is_available is False


class TestRedisRouteCacheVersion:
    def test_version_returns_int_from_redis(self, mock_redis):
        mock_redis.get.return_value = "5"
        cache = RedisRouteCache(redis_client=mock_redis)
        assert cache._version() == 5

    def test_version_returns_zero_when_key_missing(self, mock_redis):
        mock_redis.get.return_value = None
        cache = RedisRouteCache(redis_client=mock_redis)
        assert cache._version() == 0

    def test_version_returns_zero_when_redis_none(self):
        cache = RedisRouteCache()
        assert cache._version() == 0

    def test_version_returns_zero_on_redis_error(self, mock_redis):
        mock_redis.get.side_effect = RuntimeError("redis error")
        cache = RedisRouteCache(redis_client=mock_redis)
        assert cache._version() == 0


class TestRedisRouteCacheInvalidate:
    def test_invalidate_bumps_version(self, mock_redis):
        cache = RedisRouteCache(redis_client=mock_redis)
        cache.invalidate()
        mock_redis.incr.assert_called_once_with(VERSION_KEY)

    def test_invalidate_no_op_when_redis_none(self):
        cache = RedisRouteCache()
        cache.invalidate()  # no raise

    def test_invalidate_swallows_exception(self, mock_redis):
        mock_redis.incr.side_effect = RuntimeError("redis down")
        cache = RedisRouteCache(redis_client=mock_redis)
        cache.invalidate()  # no raise


# ----- _scan_keys_matching, _expire_keys_matching, _record_invalidated_specs -----


class TestRedisRouteCacheScanKeysMatching:
    def test_scan_returns_list_of_keys(self, mock_redis):
        mock_redis.scan_iter.return_value = iter(["key1", "key2"])
        cache = RedisRouteCache(redis_client=mock_redis)
        result = cache._scan_keys_matching("route_search:v*:*")
        assert result == ["key1", "key2"]
        mock_redis.scan_iter.assert_called_once_with(match="route_search:v*:*", count=100)

    def test_scan_returns_empty_on_exception(self, mock_redis):
        mock_redis.scan_iter.side_effect = RuntimeError("scan failed")
        cache = RedisRouteCache(redis_client=mock_redis)
        result = cache._scan_keys_matching("x")
        assert result == []


class TestRedisRouteCacheExpireKeysMatching:
    def test_expire_keys_matching_calls_expire_per_key(self, mock_redis):
        mock_redis.scan_iter.return_value = iter(["k1", "k2"])
        cache = RedisRouteCache(redis_client=mock_redis)
        count = cache._expire_keys_matching("route_search:v*:*", 30)
        assert count == 2
        assert mock_redis.expire.call_count == 2
        mock_redis.expire.assert_any_call("k1", 30)
        mock_redis.expire.assert_any_call("k2", 30)

    def test_expire_keys_matching_returns_zero_on_exception(self, mock_redis):
        mock_redis.scan_iter.side_effect = RuntimeError("scan failed")
        cache = RedisRouteCache(redis_client=mock_redis)
        count = cache._expire_keys_matching("x", 30)
        assert count == 0


class TestRedisRouteCacheRecordInvalidatedSpecs:
    def test_record_invalidated_specs_adds_specs_to_set(self, mock_redis):
        key = "route_search:v1:DEL:BOM:2025-02-14:2:3:cheapest"
        cache = RedisRouteCache(redis_client=mock_redis)
        cache._record_invalidated_specs([key])
        mock_redis.sadd.assert_called_once_with(INVALIDATED_SET_KEY, "DEL|BOM|2025-02-14|2|3|cheapest")

    def test_record_invalidated_specs_skips_unparseable_keys(self, mock_redis):
        cache = RedisRouteCache(redis_client=mock_redis)
        cache._record_invalidated_specs(["route_search:v1:short", "route_search:v1:DEL:BOM:2025-02-14:2:3:cheapest"])
        # one valid spec
        assert mock_redis.sadd.call_count == 1

    def test_record_invalidated_specs_no_op_when_redis_none(self):
        cache = RedisRouteCache()
        cache._record_invalidated_specs(["route_search:v1:DEL:BOM:2025-02-14:2:3:cheapest"])  # no raise

    def test_record_invalidated_specs_no_op_when_keys_empty(self, mock_redis):
        cache = RedisRouteCache(redis_client=mock_redis)
        cache._record_invalidated_specs([])
        mock_redis.sadd.assert_not_called()


# ----- invalidate_for_flight -----


class TestRedisRouteCacheInvalidateForFlight:
    def test_invalidate_for_flight_returns_zero_when_redis_none(self):
        cache = RedisRouteCache()
        assert cache.invalidate_for_flight("DEL", "BOM", [date(2025, 2, 14)]) == 0

    def test_invalidate_for_flight_returns_zero_when_dates_empty(self, mock_redis):
        cache = RedisRouteCache(redis_client=mock_redis)
        assert cache.invalidate_for_flight("DEL", "BOM", []) == 0

    def test_invalidate_for_flight_scans_direct_and_origin_dest_patterns(self, mock_redis):
        mock_redis.scan_iter.return_value = iter([])
        cache = RedisRouteCache(redis_client=mock_redis)
        cache.invalidate_for_flight("del", "bom", [date(2025, 2, 14)])
        # direct, origin-wildcard, dest-wildcard per date
        assert mock_redis.scan_iter.call_count == 3
        calls = [c[1]["match"] for c in mock_redis.scan_iter.call_args_list]
        assert any("DEL:BOM:2025-02-14" in m for m in calls)
        assert any("DEL:*:2025-02-14" in m for m in calls)
        assert any("*:BOM:2025-02-14" in m for m in calls)

    def test_invalidate_for_flight_expires_keys_with_invalidate_ttl(self, mock_redis):
        key = "route_search:v1:DEL:BOM:2025-02-14:2:3:cheapest"
        mock_redis.scan_iter.return_value = iter([key])
        cache = RedisRouteCache(redis_client=mock_redis)
        total = cache.invalidate_for_flight("DEL", "BOM", [date(2025, 2, 14)])
        assert total == 1
        mock_redis.expire.assert_called_with(key, INVALIDATE_EXPIRE_SECONDS)

    def test_invalidate_for_flight_dedupes_keys(self, mock_redis):
        key = "route_search:v1:DEL:BOM:2025-02-14:2:3:cheapest"
        # same key could match direct and origin pattern
        mock_redis.scan_iter.side_effect = [iter([key]), iter([key]), iter([])]
        cache = RedisRouteCache(redis_client=mock_redis)
        total = cache.invalidate_for_flight("DEL", "BOM", [date(2025, 2, 14)])
        assert total == 1
        assert mock_redis.expire.call_count == 1

    def test_invalidate_for_flight_records_invalidated_specs(self, mock_redis):
        key = "route_search:v1:DEL:BOM:2025-02-14:2:3:cheapest"
        mock_redis.scan_iter.return_value = iter([key])
        cache = RedisRouteCache(redis_client=mock_redis)
        cache.invalidate_for_flight("DEL", "BOM", [date(2025, 2, 14)])
        mock_redis.sadd.assert_called_with(INVALIDATED_SET_KEY, "DEL|BOM|2025-02-14|2|3|cheapest")

    def test_invalidate_for_flight_continues_when_expire_raises_on_one_key(self, mock_redis):
        """If expire() raises for one key, we log and continue; total_expired only counts successful expires."""
        k1, k2 = "route_search:v1:DEL:BOM:2025-02-14:1:3:cheapest", "route_search:v1:DEL:BOM:2025-02-14:2:3:cheapest"
        mock_redis.scan_iter.return_value = iter([k1, k2])
        mock_redis.expire.side_effect = [None, RuntimeError("expire failed")]
        cache = RedisRouteCache(redis_client=mock_redis)
        total = cache.invalidate_for_flight("DEL", "BOM", [date(2025, 2, 14)])
        assert total == 1
        assert mock_redis.expire.call_count == 2


# ----- get_route_search, set_route_search -----


class TestRedisRouteCacheGetRouteSearch:
    def test_get_returns_none_when_redis_none(self):
        cache = RedisRouteCache()
        assert cache.get_route_search("DEL", "BOM", date(2025, 2, 14), 1, 3, "cheapest") is None

    def test_get_returns_none_on_miss(self, mock_redis):
        mock_redis.get.return_value = None
        cache = RedisRouteCache(redis_client=mock_redis)
        assert cache.get_route_search("DEL", "BOM", date(2025, 2, 14), 1, 3, "cheapest") is None

    def test_get_returns_deserialized_routes_on_hit(self, mock_redis):
        mock_redis.get.return_value = '[{"route_id":"r1","segments":[]}]'
        cache = RedisRouteCache(redis_client=mock_redis)
        result = cache.get_route_search("DEL", "BOM", date(2025, 2, 14), 1, 3, "cheapest")
        assert result == [{"route_id": "r1", "segments": []}]

    def test_get_uses_current_version_for_key(self, mock_redis):
        mock_redis.get.side_effect = ["2", None]  # version then get(key)
        cache = RedisRouteCache(redis_client=mock_redis)
        cache.get_route_search("DEL", "BOM", date(2025, 2, 14), 1, 3, "cheapest")
        # First get is VERSION_KEY, second is the cache key
        cache_key = mock_redis.get.call_args_list[1][0][0]
        assert ":v2:" in cache_key

    def test_get_increments_access_score_on_hit(self, mock_redis):
        mock_redis.get.return_value = '[{"route_id":"r1","segments":[]}]'
        cache = RedisRouteCache(redis_client=mock_redis)
        cache.get_route_search("DEL", "BOM", date(2025, 2, 14), 1, 3, "cheapest")
        mock_redis.zincrby.assert_called_once_with(ACCESS_ZSET_KEY, 1, "DEL|BOM|2025-02-14|1|3|cheapest")

    def test_get_returns_none_on_redis_error(self, mock_redis):
        mock_redis.get.side_effect = RuntimeError("redis error")
        cache = RedisRouteCache(redis_client=mock_redis)
        assert cache.get_route_search("DEL", "BOM", date(2025, 2, 14), 1, 3, "cheapest") is None

    def test_get_normalizes_origin_dest_to_upper_in_key(self, mock_redis):
        mock_redis.get.return_value = None
        cache = RedisRouteCache(redis_client=mock_redis)
        cache.get_route_search("del", "bom", date(2025, 2, 14), 1, 3, "cheapest")
        call_args = mock_redis.get.call_args[0][0]
        assert "DEL" in call_args and "BOM" in call_args

    def test_get_hit_returns_routes_even_if_zincrby_fails(self, mock_redis):
        """On cache hit, access is recorded; if zincrby raises, we still return the routes."""
        mock_redis.get.return_value = '[{"route_id":"r1","segments":[]}]'
        mock_redis.zincrby.side_effect = RuntimeError("zset error")
        cache = RedisRouteCache(redis_client=mock_redis)
        result = cache.get_route_search("DEL", "BOM", date(2025, 2, 14), 1, 3, "cheapest")
        assert result == [{"route_id": "r1", "segments": []}]


class TestRedisRouteCacheSetRouteSearch:
    def test_set_no_op_when_redis_none(self):
        cache = RedisRouteCache()
        cache.set_route_search(
            "DEL", "BOM", date(2025, 2, 14), 1, 3, "cheapest", [{"route_id": "r1", "segments": []}]
        )  # no raise

    def test_set_calls_setex_with_ttl(self, mock_redis):
        cache = RedisRouteCache(redis_client=mock_redis, ttl_seconds=3600)
        cache.set_route_search(
            "DEL", "BOM", date(2025, 2, 14), 1, 3, "cheapest", [{"route_id": "r1", "segments": []}]
        )
        mock_redis.setex.assert_called_once()
        args = mock_redis.setex.call_args[0]
        assert args[1] == 3600
        assert '"route_id": "r1"' in args[2]

    def test_set_adds_spec_to_published_and_access_zset(self, mock_redis):
        cache = RedisRouteCache(redis_client=mock_redis)
        cache.set_route_search(
            "DEL", "BOM", date(2025, 2, 14), 1, 3, "cheapest", [{"route_id": "r1", "segments": []}]
        )
        mock_redis.sadd.assert_called_with(PUBLISHED_SET_KEY, "DEL|BOM|2025-02-14|1|3|cheapest")
        mock_redis.zadd.assert_called_with(ACCESS_ZSET_KEY, {"DEL|BOM|2025-02-14|1|3|cheapest": 0})

    def test_set_serializes_datetime_in_segments(self, mock_redis):
        dt = datetime(2025, 2, 14, 10, 0, 0)
        routes = [{"route_id": "r1", "segments": [{"departure_time": dt, "arrival_time": dt}]}]
        cache = RedisRouteCache(redis_client=mock_redis)
        cache.set_route_search("DEL", "BOM", date(2025, 2, 14), 1, 3, "cheapest", routes)
        payload = mock_redis.setex.call_args[0][2]
        assert "2025-02-14T10:00:00" in payload

    def test_set_no_op_on_redis_error(self, mock_redis):
        mock_redis.setex.side_effect = RuntimeError("redis error")
        cache = RedisRouteCache(redis_client=mock_redis)
        cache.set_route_search(
            "DEL", "BOM", date(2025, 2, 14), 1, 3, "cheapest", [{"route_id": "r1", "segments": []}]
        )
        # Should not raise; sadd/zadd may or may not be called depending on order
        mock_redis.setex.assert_called_once()


# ----- get_refresh_specs -----


class TestRedisRouteCacheGetRefreshSpecs:
    def test_get_refresh_specs_returns_empty_when_redis_none(self):
        cache = RedisRouteCache()
        assert cache.get_refresh_specs() == []

    def test_get_refresh_specs_returns_invalidated_first(self, mock_redis):
        mock_redis.smembers.side_effect = [
            {"DEL|BOM|2025-02-14|1|3|cheapest"},
            set(),
        ]
        mock_redis.get.return_value = None  # stale
        mock_redis.zscore.return_value = 0.0
        cache = RedisRouteCache(redis_client=mock_redis)
        # get_route_search is called for stale check for published; invalidated path doesn't need it for first batch
        result = cache.get_refresh_specs(limit_invalidated=10, limit_hot_stale=5)
        assert ("DEL", "BOM", date(2025, 2, 14), 1, 3) in result

    def test_get_refresh_specs_removes_spec_from_invalidated_after_consuming(self, mock_redis):
        spec = "DEL|BOM|2025-02-14|1|3|cheapest"
        mock_redis.smembers.side_effect = [[spec], set()]
        mock_redis.get.return_value = None
        mock_redis.zscore.return_value = 0.0
        cache = RedisRouteCache(redis_client=mock_redis)
        cache.get_refresh_specs(limit_invalidated=10, limit_hot_stale=5)
        mock_redis.srem.assert_called_with(INVALIDATED_SET_KEY, spec)

    def test_get_refresh_specs_respects_limit_invalidated(self, mock_redis):
        # Use distinct (origin, dest) so we get 3 unique 5-tuples
        specs = [
            "A|B|2025-02-14|1|3|cheapest",
            "C|D|2025-02-14|1|3|cheapest",
            "E|F|2025-02-14|1|3|cheapest",
            "G|H|2025-02-14|1|3|cheapest",
        ]
        mock_redis.smembers.side_effect = [set(specs), set()]
        mock_redis.get.return_value = None
        mock_redis.zscore.return_value = 0.0
        cache = RedisRouteCache(redis_client=mock_redis)
        result = cache.get_refresh_specs(limit_invalidated=3, limit_hot_stale=0)
        assert len(result) == 3

    def test_get_refresh_specs_skips_invalid_specs(self, mock_redis):
        mock_redis.smembers.side_effect = [{"DEL|BOM|bad-date|1|3|cheapest", "DEL|BOM|2025-02-14|1|3|cheapest"}, set()]
        mock_redis.get.return_value = None
        mock_redis.zscore.return_value = 0.0
        cache = RedisRouteCache(redis_client=mock_redis)
        result = cache.get_refresh_specs(limit_invalidated=10, limit_hot_stale=0)
        assert len(result) == 1
        assert result[0] == ("DEL", "BOM", date(2025, 2, 14), 1, 3)

    def test_get_refresh_specs_stale_ordered_by_access_score(self, mock_redis):
        mock_redis.smembers.side_effect = [set(), {"DEL|BOM|2025-02-14|1|3|cheapest", "JFK|LAX|2025-02-14|1|3|cheapest"}]
        mock_redis.get.return_value = None  # both stale
        mock_redis.zscore.side_effect = lambda k, s: 10.0 if "JFK" in s else 5.0
        cache = RedisRouteCache(redis_client=mock_redis)
        result = cache.get_refresh_specs(limit_invalidated=0, limit_hot_stale=10)
        # JFK|LAX has higher score so should appear first
        assert result[0] == ("JFK", "LAX", date(2025, 2, 14), 1, 3)

    def test_get_refresh_specs_skips_non_stale_published(self, mock_redis):
        mock_redis.smembers.side_effect = [set(), {"DEL|BOM|2025-02-14|1|3|cheapest"}]
        # first get = version, second = actual key; return hit so not stale
        mock_redis.get.side_effect = ["1", '[{"route_id":"r1","segments":[]}]']
        cache = RedisRouteCache(redis_client=mock_redis)
        result = cache.get_refresh_specs(limit_invalidated=0, limit_hot_stale=10)
        assert len(result) == 0

    def test_get_refresh_specs_returns_unique_five_tuples(self, mock_redis):
        # same (origin, dest, date, num_seats, max_hops) with cheapest and fastest -> one tuple
        mock_redis.smembers.side_effect = [
            set(),
            {"DEL|BOM|2025-02-14|1|3|cheapest", "DEL|BOM|2025-02-14|1|3|fastest"},
        ]
        mock_redis.get.return_value = None
        mock_redis.zscore.return_value = 1.0
        cache = RedisRouteCache(redis_client=mock_redis)
        result = cache.get_refresh_specs(limit_invalidated=0, limit_hot_stale=10)
        assert len(result) == 1
        assert result[0] == ("DEL", "BOM", date(2025, 2, 14), 1, 3)

    def test_get_refresh_specs_returns_empty_on_exception(self, mock_redis):
        mock_redis.smembers.side_effect = RuntimeError("redis error")
        cache = RedisRouteCache(redis_client=mock_redis)
        result = cache.get_refresh_specs()
        assert result == []
