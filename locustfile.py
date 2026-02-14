"""
Load test: search and booking.

Targets:
  - Search: 1k avg RPS, 3k peak RPS; p90 latency <= 100ms
  - Booking: 100 avg RPS, 300 peak RPS; p90 latency <= 300ms

Run:
  UI:    locust -f locustfile.py --host=http://localhost:8000
  Headless (avg then peak): scripts/load_test_run.py
  Or:    locust -f locustfile.py --host=http://localhost:8000 --headless \
           -u 1100 -r 200 --run-time 120s
         (1000 search + 100 booking users via class weights 10:1)
"""
import os
import random
import time
from datetime import date, timedelta

from locust import HttpUser, task, between

LOAD_TEST_HOST = os.environ.get("LOAD_TEST_HOST", "http://localhost:8000")

# Shared state for booking: tokens and route_ids (filled by first booking users)
_tokens = []
_route_ids = []
_tokens_lock = None

try:
    import threading
    _tokens_lock = threading.Lock()
except Exception:
    pass


def _ensure_route_ids(client):
    """Ensure we have at least one route_id in the pool (search then store)."""
    global _route_ids
    if _route_ids:
        return
    future = (date.today() + timedelta(days=14)).strftime("%Y-%m-%d")
    with client.get(
        "/api/v1/flights/search",
        params={"origin": "DEL", "destination": "BOM", "date": future, "num_seats": 1},
        name="/search (seed)",
        catch_response=True,
    ) as r:
        if r.status_code == 200:
            data = r.json()
            routes = data.get("data", {}).get("routes", [])
            for ro in routes[:20]:
                rid = ro.get("route_id")
                if rid:
                    _route_ids.append(rid)
        if not _route_ids:
            pass  # next booking will retry


def _get_token(client):
    """Register and login, return token; store in pool."""
    global _tokens
    suffix = f"{int(time.time() * 1000)}_{random.randint(0, 99999)}"
    username = f"load_{suffix}"
    email = f"{username}@loadtest.example.com"
    password = "LoadTestPass123"
    with client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "full_name": "Load Test User",
        },
        name="/auth/register",
        catch_response=True,
    ) as resp:
        if resp.status_code != 200:
            resp.failure(f"register {resp.status_code}")
            return None
        token = resp.json().get("data", {}).get("access_token")
        if token and _tokens_lock:
            try:
                _tokens_lock.acquire()
                _tokens.append(token)
            finally:
                _tokens_lock.release()
        return token


class SearchUser(HttpUser):
    """User that only hits search. Target 1k avg / 3k peak RPS."""
    host = LOAD_TEST_HOST
    weight = 10
    wait_time = between(0, 0.02)  # minimal wait to maximize RPS

    @task(1)
    def search(self):
        future = (date.today() + timedelta(days=random.randint(7, 21))).strftime("%Y-%m-%d")
        origins = ["DEL", "BOM", "BLR", "MAA", "CCU", "HYD"]
        dests = ["DEL", "BOM", "BLR", "MAA", "CCU", "HYD"]
        origin = random.choice(origins)
        dest = random.choice([d for d in dests if d != origin] or dests)
        self.client.get(
            "/api/v1/flights/search",
            params={
                "origin": origin,
                "destination": dest,
                "date": future,
                "num_seats": random.randint(1, 3),
                "max_hops": 3,
                "sort_by": random.choice(["cheapest", "fastest"]),
            },
            name="/flights/search",
        )


class BookingUser(HttpUser):
    """User that searches (to seed route_ids) then books. Target 100 avg / 300 peak RPS."""
    host = LOAD_TEST_HOST
    weight = 1
    wait_time = between(0, 0.05)

    def on_start(self):
        self.token = _get_token(self.client)
        _ensure_route_ids(self.client)

    @task(1)
    def create_booking(self):
        if not self.token:
            return
        route_id = None
        if _route_ids:
            route_id = random.choice(_route_ids)
        else:
            future = (date.today() + timedelta(days=14)).strftime("%Y-%m-%d")
            with self.client.get(
                "/api/v1/flights/search",
                params={"origin": "DEL", "destination": "BOM", "date": future, "num_seats": 1},
                name="/search (booking)",
                catch_response=True,
            ) as r:
                if r.status_code == 200:
                    routes = r.json().get("data", {}).get("routes", [])
                    if routes:
                        route_id = routes[0].get("route_id")
        if not route_id:
            return
        with self.client.post(
            "/api/v1/bookings",
            headers={"Authorization": f"Bearer {self.token}"},
            json={
                "route_id": route_id,
                "num_seats": 1,
                "passenger_details": [
                    {"name": "Load Test Pax", "age": 30, "id_type": "AADHAAR", "id_number": "111122223333"}
                ],
                "payment_method": "CREDIT_CARD",
            },
            name="/bookings",
            catch_response=True,
        ) as resp:
            if resp.status_code in (200, 409):
                resp.success()
            elif resp.status_code in (422, 404, 500):
                resp.failure(f"status {resp.status_code}")


# Latency thresholds (ms) - checked by scripts/load_test_run.py
SEARCH_P90_MS = 100
BOOKING_P90_MS = 300
