# API request examples

Base URL: `http://localhost:8000` (or set `API_BASE_URL`). All authenticated endpoints use `Authorization: Bearer <token>`.

---

## Health & root (no auth)

### GET /health
```bash
curl -X GET "http://localhost:8000/health"
```

### GET /
```bash
curl -X GET "http://localhost:8000/"
```

---

## Auth

### POST /api/v1/auth/login
**Body:** form-data or `application/x-www-form-urlencoded` with `username` and `password`. (Do not send JSON; use form fields.)

```bash
curl -X POST "http://localhost:8000/api/v1/auth/login" \
  -d "username=jane" \
  -d "password=secret123"
```

### POST /api/v1/auth/register
**Body:** `RegisterRequest` (JSON)

```bash
curl -X POST "http://localhost:8000/api/v1/auth/register" \
  -H "Content-Type: application/json" \
  -d '{
    "username": "jane",
    "email": "jane@example.com",
    "password": "secret123",
    "full_name": "Jane Doe",
    "phone": "+919876543210"
  }'
```

---

## Users (JWT required)

### GET /api/v1/users/me
**Headers:** `Authorization: Bearer <access_token>`

```bash
curl -X GET "http://localhost:8000/api/v1/users/me" \
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN"
```

---

## Flights (no auth)

### GET /api/v1/flights/search
**Query params:** `origin`, `destination`, `date` (YYYY-MM-DD), optional: `num_seats`, `max_hops`, `sort_by`

```bash
curl -X GET "http://localhost:8000/api/v1/flights/search?origin=DEL&destination=BOM&date=2025-03-01&num_seats=1&max_hops=3&sort_by=cheapest"
```

```bash
curl -X GET "http://localhost:8000/api/v1/flights/search?origin=DEL&destination=BOM&date=2025-03-01&sort_by=fastest"
```

---

## Bookings (JWT required)

### POST /api/v1/bookings
**Headers:** `Authorization: Bearer <access_token>`  
**Body:** `BookingRequest` (JSON). `route_id` from search response; `passenger_details` length must match `num_seats`.

```bash
curl -X POST "http://localhost:8000/api/v1/bookings" \
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "route_id": "44444444-4444-4444-4444-444444444444",
    "num_seats": 1,
    "passenger_details": [
      {
        "name": "Jane Doe",
        "age": 30,
        "id_type": "PASSPORT",
        "id_number": "AB1234567"
      }
    ],
    "payment_method": "CREDIT_CARD"
  }'
```

### GET /api/v1/bookings/{booking_reference}
**Headers:** `Authorization: Bearer <access_token>`

```bash
curl -X GET "http://localhost:8000/api/v1/bookings/IN6EABC123" \
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN"
```

---

## Payments (no auth for verify)

### POST /api/v1/payments/verify
**Body:** `PaymentVerifyRequest` (JSON). Provide either `payment_id` or `payment_reference`.

```bash
curl -X POST "http://localhost:8000/api/v1/payments/verify" \
  -H "Content-Type: application/json" \
  -d '{"payment_reference": "psp-ref-456"}'
```

```bash
curl -X POST "http://localhost:8000/api/v1/payments/verify" \
  -H "Content-Type: application/json" \
  -d '{"payment_id": "55555555-5555-5555-5555-555555555555"}'
```

---

## Admin (admin token required)

**Headers:** `Authorization: Bearer <ADMIN_TOKEN>` (from config `ADMIN_TOKEN`).

### POST /api/v1/admin/flights/ingest
**Body:** `IngestFlightRequest` (JSON)

```bash
curl -X POST "http://localhost:8000/api/v1/admin/flights/ingest" \
  -H "Authorization: Bearer admin-token" \
  -H "Content-Type: application/json" \
  -d '{
    "flight_number": "6E123",
    "origin_code": "DEL",
    "dest_code": "BOM",
    "scheduled_departure_time": "10:00:00",
    "scheduled_arrival_time": "12:15:00",
    "total_seats": 180,
    "instances": [
      {
        "flight_date": "2025-03-01",
        "seats_available": 50,
        "base_price_per_seat": 4500.00,
        "status": "ACTIVE"
      }
    ]
  }'
```

### POST /api/v1/admin/payments/check
**Query params (optional):** `limit` (default 100, max 500)

```bash
curl -X POST "http://localhost:8000/api/v1/admin/payments/check?limit=100" \
  -H "Authorization: Bearer admin-token"
```

### POST /api/v1/admin/cache/refresh
**Body:** `CacheRefreshRequest` (JSON). Warm route cache for given searches.

```bash
curl -X POST "http://localhost:8000/api/v1/admin/cache/refresh" \
  -H "Authorization: Bearer admin-token" \
  -H "Content-Type: application/json" \
  -d '{
    "searches": [
      {
        "origin_code": "DEL",
        "dest_code": "BOM",
        "flight_date": "2025-03-01",
        "num_seats": 1,
        "max_hops": 3
      }
    ],
    "use_threads": false,
    "batch_size": 50,
    "max_workers": 4
  }'
```

### POST /api/v1/admin/cache/refresh/prioritized
**Query params (optional):** `limit_invalidated` (default 500), `limit_hot_stale` (default 200). No body.

```bash
curl -X POST "http://localhost:8000/api/v1/admin/cache/refresh/prioritized?limit_invalidated=500&limit_hot_stale=200" \
  -H "Authorization: Bearer admin-token"
```
