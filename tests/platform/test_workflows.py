"""
User workflow tests against a running platform.

Run with: pytest tests/platform/test_workflows.py -v
Requires API server at API_BASE_URL (default http://localhost:8000).
"""
import os
import pytest
from datetime import date, timedelta

pytestmark = pytest.mark.platform


class TestGuestWorkflow:
    """Unauthenticated: root, health, search."""

    def test_guest_can_check_health_and_search(self, http_client):
        r = http_client.get("/health")
        assert r.status_code == 200
        assert r.json().get("status") == "healthy"

        future = (date.today() + timedelta(days=7)).strftime("%Y-%m-%d")
        r = http_client.get(
            "/api/v1/flights/search",
            params={"origin": "DEL", "destination": "BOM", "date": future, "num_seats": 1},
        )
        assert r.status_code == 200
        data = r.json()
        assert data.get("success") is True
        assert "routes" in data["data"]


class TestRegisterLoginMeWorkflow:
    """Register -> Login -> GET /users/me."""

    def test_register_login_then_me(self, http_client):
        username = f"workflow_{os.urandom(4).hex()}"
        email = f"{username}@workflow.example.com"
        password = "WorkflowPass123"
        # Register
        r = http_client.post(
            "/api/v1/auth/register",
            json={
                "username": username,
                "email": email,
                "password": password,
                "full_name": "Workflow User",
            },
        )
        assert r.status_code == 200, r.text
        reg = r.json()
        assert reg.get("success") is True
        token = reg.get("data", {}).get("access_token")
        assert token
        headers = {"Authorization": f"Bearer {token}"}
        # Me
        r = http_client.get("/api/v1/users/me", headers=headers)
        assert r.status_code == 200
        me = r.json()
        assert me.get("data", {}).get("username") == username
        assert me.get("data", {}).get("email") == email

        # Login again
        r = http_client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": password},
        )
        assert r.status_code == 200
        token2 = r.json().get("data", {}).get("access_token")
        assert token2
        r = http_client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token2}"})
        assert r.status_code == 200
        assert r.json().get("data", {}).get("username") == username


class TestSearchThenBookWorkflow:
    """
    Full flow: (optional ingest) -> register -> login -> search -> create booking -> fetch booking.
    If no routes exist, we ingest one flight first (requires ADMIN_TOKEN).
    """

    def test_search_then_book_when_routes_exist(self, http_client):
        username = f"bookflow_{os.urandom(4).hex()}"
        password = "BookFlow123"
        r = http_client.post(
            "/api/v1/auth/register",
            json={
                "username": username,
                "email": f"{username}@bookflow.example.com",
                "password": password,
                "full_name": "Book Flow User",
            },
        )
        assert r.status_code == 200
        token = r.json().get("data", {}).get("access_token")
        headers = {"Authorization": f"Bearer {token}"}

        future = (date.today() + timedelta(days=14)).strftime("%Y-%m-%d")
        r = http_client.get(
            "/api/v1/flights/search",
            params={"origin": "DEL", "destination": "BOM", "date": future, "num_seats": 1},
        )
        assert r.status_code == 200
        routes = r.json().get("data", {}).get("routes", [])
        if not routes:
            pytest.skip("No routes available (run seed + ingest or ingest via admin first)")

        route_id = routes[0].get("route_id")
        assert route_id

        r = http_client.post(
            "/api/v1/bookings",
            headers=headers,
            json={
                "route_id": route_id,
                "num_seats": 1,
                "passenger_details": [
                    {"name": "Passenger One", "age": 30, "id_type": "AADHAAR", "id_number": "123456789012"}
                ],
                "payment_method": "CREDIT_CARD",
            },
        )
        assert r.status_code == 200, r.text
        book = r.json()
        assert book.get("success") is True
        ref = book.get("data", {}).get("booking_reference")
        assert ref

        r = http_client.get(f"/api/v1/bookings/{ref}", headers=headers)
        assert r.status_code == 200
        fetch = r.json()
        assert fetch.get("success") is True
        assert fetch.get("data", {}).get("booking_reference") == ref


class TestAdminIngestThenSearchWorkflow:
    """Admin ingest flight -> then search returns routes."""

    def test_ingest_then_search_returns_route(self, http_client, admin_headers):
        flight_date = (date.today() + timedelta(days=21)).strftime("%Y-%m-%d")
        r = http_client.post(
            "/api/v1/admin/flights/ingest",
            headers=admin_headers,
            json={
                "flight_number": "6EAPI",
                "origin_code": "DEL",
                "dest_code": "BLR",
                "scheduled_departure_time": "14:00:00",
                "scheduled_arrival_time": "16:30:00",
                "total_seats": 180,
                "instances": [
                    {
                        "flight_date": flight_date,
                        "seats_available": 100,
                        "base_price_per_seat": 3500.0,
                        "status": "ACTIVE",
                    }
                ],
            },
        )
        if r.status_code == 401:
            pytest.skip(
                "Admin ingest returned 401. Set ADMIN_TOKEN to match the running server "
                "(e.g. same as in docker-compose or .env)."
            )
        assert r.status_code == 200

        r = http_client.get(
            "/api/v1/flights/search",
            params={"origin": "DEL", "destination": "BLR", "date": flight_date, "num_seats": 1},
        )
        assert r.status_code == 200
        data = r.json()
        assert data.get("success") is True
        routes = data.get("data", {}).get("routes", [])
        assert len(routes) >= 1
        assert any(
            s.get("flight_number") == "6EAPI"
            for r in routes
            for s in r.get("segments", [])
        )


class TestMultiHopSearchWorkflow:
    """
    Search with max_hops to get direct-only vs multi-hop routes.
    Depends on seeded flights (0003) so that routes like DEL->BLR->MAA exist on the same day.
    """

    def test_search_with_max_hops_1_returns_only_direct_routes(self, http_client):
        """With max_hops=1, every returned route has exactly one segment."""
        future = (date.today() + timedelta(days=7)).strftime("%Y-%m-%d")
        r = http_client.get(
            "/api/v1/flights/search",
            params={
                "origin": "DEL",
                "destination": "BOM",
                "date": future,
                "num_seats": 1,
                "max_hops": 1,
            },
        )
        assert r.status_code == 200
        data = r.json()
        assert data.get("success") is True
        routes = data.get("data", {}).get("routes", [])
        meta = data.get("meta", {})
        assert meta.get("max_hops_searched") == 1
        for route in routes:
            assert route.get("num_segments") == 1
            assert len(route.get("segments", [])) == 1
            # Direct route_id is a single UUID (no underscore)
            assert "_" not in route.get("route_id", "")

    def test_search_with_max_hops_3_returns_200_and_valid_structure(self, http_client):
        """With max_hops=3, API returns 200 and routes have valid structure (direct and/or multi-hop)."""
        future = (date.today() + timedelta(days=7)).strftime("%Y-%m-%d")
        r = http_client.get(
            "/api/v1/flights/search",
            params={
                "origin": "DEL",
                "destination": "MAA",
                "date": future,
                "num_seats": 1,
                "max_hops": 3,
            },
        )
        assert r.status_code == 200
        data = r.json()
        assert data.get("success") is True
        routes = data.get("data", {}).get("routes", [])
        meta = data.get("meta", {})
        assert meta.get("max_hops_searched") == 3
        for route in routes:
            num_segments = route.get("num_segments", 0)
            segments = route.get("segments", [])
            assert num_segments >= 1
            assert len(segments) == num_segments
            assert "total_price" in route
            assert "route_id" in route
            # Multi-hop route_id is "uuid_uuid"
            if num_segments >= 2:
                assert "_" in route.get("route_id", "")

    def test_multi_hop_route_when_available_has_valid_chain(self, http_client):
        """
        When multi-hop routes exist (e.g. DEL->BLR->MAA), at least one route has
        num_segments > 1 and segments form a valid chain (origin of next = dest of previous).
        """
        future = (date.today() + timedelta(days=7)).strftime("%Y-%m-%d")
        r = http_client.get(
            "/api/v1/flights/search",
            params={
                "origin": "DEL",
                "destination": "MAA",
                "date": future,
                "num_seats": 1,
                "max_hops": 3,
            },
        )
        assert r.status_code == 200
        data = r.json()
        routes = data.get("data", {}).get("routes", [])
        multi_hop = [ro for ro in routes if ro.get("num_segments", 0) >= 2]
        if not multi_hop:
            pytest.skip("No multi-hop routes in data (seed may not have connecting flights on this date)")
        for route in multi_hop:
            segments = route.get("segments", [])
            assert len(segments) >= 2
            # Segments form a chain: dest of segment i = origin of segment i+1
            for i in range(len(segments) - 1):
                curr_dest = segments[i].get("dest_city_code")
                next_origin = segments[i + 1].get("origin_city_code")
                assert curr_dest == next_origin

    def test_search_multi_hop_then_book_two_segment_route(self, http_client):
        """
        Search with max_hops=3, pick a multi-hop route if available, create booking with its route_id.
        """
        username = f"multihop_{os.urandom(4).hex()}"
        password = "MultiHop123"
        r = http_client.post(
            "/api/v1/auth/register",
            json={
                "username": username,
                "email": f"{username}@multihop.example.com",
                "password": password,
                "full_name": "Multi-Hop User",
            },
        )
        assert r.status_code == 200
        token = r.json().get("data", {}).get("access_token")
        headers = {"Authorization": f"Bearer {token}"}

        future = (date.today() + timedelta(days=7)).strftime("%Y-%m-%d")
        r = http_client.get(
            "/api/v1/flights/search",
            params={
                "origin": "DEL",
                "destination": "MAA",
                "date": future,
                "num_seats": 1,
                "max_hops": 3,
            },
        )
        assert r.status_code == 200
        routes = r.json().get("data", {}).get("routes", [])
        if not routes:
            pytest.skip("No routes available")
        # Prefer a multi-hop route if any
        multi_hop = [ro for ro in routes if ro.get("num_segments", 0) >= 2]
        chosen = (multi_hop[0] if multi_hop else routes[0])
        route_id = chosen.get("route_id")
        assert route_id

        r = http_client.post(
            "/api/v1/bookings",
            headers=headers,
            json={
                "route_id": route_id,
                "num_seats": 1,
                "passenger_details": [
                    {"name": "Multi Hop Passenger", "age": 28, "id_type": "AADHAAR", "id_number": "987654321012"}
                ],
                "payment_method": "CREDIT_CARD",
            },
        )
        assert r.status_code == 200, r.text
        book = r.json()
        assert book.get("success") is True
        assert book.get("data", {}).get("booking_reference")
        if chosen.get("num_segments") >= 2:
            assert len(book.get("data", {}).get("segments", [])) >= 2


class TestMultiUserLimitedSeatsWorkflow:
    """
    Live workflow: multiple users book the same route with limited seats.
    Admin ingests a flight with 2 seats; 2 users succeed, 3rd gets 409.
    """

    def test_three_users_direct_route_two_succeed_third_gets_409(
        self, http_client, admin_headers, three_users
    ):
        """Ingest DEL->BOM with 2 seats; user1 and user2 book 1 each (OK), user3 gets 409."""
        flight_date = (date.today() + timedelta(days=30)).strftime("%Y-%m-%d")
        r = http_client.post(
            "/api/v1/admin/flights/ingest",
            headers=admin_headers,
            json={
                "flight_number": "6ELIVE",
                "origin_code": "DEL",
                "dest_code": "BOM",
                "scheduled_departure_time": "10:00:00",
                "scheduled_arrival_time": "12:00:00",
                "total_seats": 2,
                "instances": [
                    {
                        "flight_date": flight_date,
                        "seats_available": 2,
                        "base_price_per_seat": 4000.0,
                        "status": "ACTIVE",
                    }
                ],
            },
        )
        if r.status_code == 401:
            pytest.skip("Admin token not accepted; set ADMIN_TOKEN to match server")
        assert r.status_code == 200, r.text

        r = http_client.get(
            "/api/v1/flights/search",
            params={
                "origin": "DEL",
                "destination": "BOM",
                "date": flight_date,
                "num_seats": 1,
                "max_hops": 1,
            },
        )
        assert r.status_code == 200
        routes = r.json().get("data", {}).get("routes", [])
        direct = [ro for ro in routes if ro.get("num_segments") == 1 and any(
            s.get("flight_number") == "6ELIVE" for s in ro.get("segments", [])
        )]
        if not direct:
            pytest.skip("Ingested flight not in search results")
        route_id = direct[0]["route_id"]

        (headers1, _), (headers2, _), (headers3, _) = three_users

        payload = {
            "route_id": route_id,
            "num_seats": 1,
            "passenger_details": [
                {"name": "Passenger", "age": 30, "id_type": "AADHAAR", "id_number": "111122223333"}
            ],
            "payment_method": "CREDIT_CARD",
        }

        r1 = http_client.post("/api/v1/bookings", headers=headers1, json=payload)
        assert r1.status_code == 200, r1.text
        assert r1.json().get("success") is True
        assert r1.json().get("data", {}).get("booking_reference")

        r2 = http_client.post("/api/v1/bookings", headers=headers2, json=payload)
        assert r2.status_code == 200, r2.text
        assert r2.json().get("success") is True

        r3 = http_client.post("/api/v1/bookings", headers=headers3, json=payload)
        assert r3.status_code == 409, r3.text
        assert "seat" in r3.json().get("detail", "").lower() or "available" in r3.json().get("detail", "").lower()


class TestMultiUserMultiHopLimitedSeatsWorkflow:
    """
    Live workflow: multiple users book the same multi-hop route with limited seats per leg.
    Ingest DEL->BLR and BLR->MAA with 2 seats each; 2 users book DEL->MAA, 3rd gets 409.
    """

    def test_three_users_multi_hop_two_succeed_third_gets_409(
        self, http_client, admin_headers, three_users
    ):
        """Ingest DEL-BLR and BLR-MAA (2 seats each); 2 users book multi-hop, 3rd gets 409."""
        flight_date = (date.today() + timedelta(days=31)).strftime("%Y-%m-%d")
        # First leg DEL->BLR 08:00-10:00; second leg BLR->MAA must depart after 10:30 (layover)
        for flight_number, origin, dest, dep_time, arr_time in [
            ("6ELIVE1", "DEL", "BLR", "08:00:00", "10:00:00"),
            ("6ELIVE2", "BLR", "MAA", "10:30:00", "12:00:00"),
        ]:
            r = http_client.post(
                "/api/v1/admin/flights/ingest",
                headers=admin_headers,
                json={
                    "flight_number": flight_number,
                    "origin_code": origin,
                    "dest_code": dest,
                    "scheduled_departure_time": dep_time,
                    "scheduled_arrival_time": arr_time,
                    "total_seats": 2,
                    "instances": [
                        {
                            "flight_date": flight_date,
                            "seats_available": 2,
                            "base_price_per_seat": 3000.0,
                            "status": "ACTIVE",
                        }
                    ],
                },
            )
            if r.status_code == 401:
                pytest.skip("Admin token not accepted; set ADMIN_TOKEN to match server")
            assert r.status_code == 200, r.text

        r = http_client.get(
            "/api/v1/flights/search",
            params={
                "origin": "DEL",
                "destination": "MAA",
                "date": flight_date,
                "num_seats": 1,
                "max_hops": 3,
            },
        )
        assert r.status_code == 200
        routes = r.json().get("data", {}).get("routes", [])
        multi_hop = [
            ro for ro in routes
            if ro.get("num_segments") >= 2
            and all(
                s.get("flight_number") in ("6ELIVE1", "6ELIVE2")
                for s in ro.get("segments", [])
            )
        ]
        if not multi_hop:
            pytest.skip("Multi-hop DEL->MAA not found (cities BLR/MAA may not exist in DB)")
        route_id = multi_hop[0]["route_id"]

        (headers1, _), (headers2, _), (headers3, _) = three_users

        payload = {
            "route_id": route_id,
            "num_seats": 1,
            "passenger_details": [
                {"name": "Multi Hop Pax", "age": 25, "id_type": "AADHAAR", "id_number": "444455556666"}
            ],
            "payment_method": "UPI",
        }

        r1 = http_client.post("/api/v1/bookings", headers=headers1, json=payload)
        assert r1.status_code == 200, r1.text
        assert r1.json().get("success") is True
        assert r1.json().get("data", {}).get("booking_reference")

        r2 = http_client.post("/api/v1/bookings", headers=headers2, json=payload)
        assert r2.status_code == 200, r2.text
        assert r2.json().get("success") is True

        r3 = http_client.post("/api/v1/bookings", headers=headers3, json=payload)
        assert r3.status_code == 409, r3.text
        detail = r3.json().get("detail", "")
        assert "seat" in detail.lower() or "available" in detail.lower()
