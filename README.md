# Flight Booking System

A production-ready flight booking system API built with FastAPI and PostgreSQL.

## Features

- **Flight Search**: Direct and indirect flights (up to 3-4 hops)
- **Booking**: Atomic booking with inventory locking
- **Payment Integration**: Payment tracking and status management
- **Payment Checker Service**: Async sync of pending payments with PSP; on-demand verify and background check-all
- **Admin API**: Flight ingestion and management
- **High Performance**: Optimized for <100ms search latency (p90)

## Architecture

- **Framework**: FastAPI (Python)
- **Database**: PostgreSQL with recursive CTEs for multi-hop search
- **ORM**: SQLAlchemy
- **Validation**: Pydantic
- **Structure**: Clean architecture (Models → Repositories → Services → Controllers)

## Project Structure

```
cred/
├── alembic/                # Alembic migrations
├── api/                    # API routes and dependencies
│   ├── routes/             # Route handlers (auth, user, flight, booking, admin, payment)
│   └── dependencies.py     # Auth (JWT), DB, route cache dependencies
├── cache/                  # Redis (route cache, expiry windows)
├── config.py               # Application configuration
├── controllers/            # API handlers (delegate to services)
├── database/               # DB connection and session
├── gateways/               # External services (PSP client)
├── models/                 # SQLAlchemy models
├── primitives/             # Shared enums (status, etc.)
├── repositories/           # Data access layer
├── schemas/                # Pydantic request/response schemas
├── services/               # Business logic
├── utils/                  # Utilities (errors, validators, JWT)
├── main.py                 # FastAPI application entry
├── run.py                  # Run via uvicorn (with LOG_LEVEL)
├── run_cache_refresh.py    # Cache-refresh worker
├── run_expiry_processor.py # Expiry-processor worker
├── run_payment_checker.py  # Payment-checker worker
├── scripts/                # Load-test runner, etc.
├── tests/                  # Unit, e2e, platform tests
├── docs/                   # Design, diagrams, API examples
├── Pipfile / requirements.txt
└── docker-compose.yml      # App + DB + Redis + workers
```

## Setup

### Quick start (Docker)

```bash
make image
make start-dev-backend
```

API: `http://localhost:8000` — Docs: `http://localhost:8000/docs`

### Local development (without Docker)

**1. Install dependencies**

```bash
pipenv install
pipenv shell   # optional: activate the virtualenv
# or: pip install -r requirements.txt
```

**2. Configure environment**

```bash
cp .env.example .env
```

Update `.env` with your database credentials and secrets.

**3. Setup database**

```sql
CREATE DATABASE flight_booking_db;
```

```bash
alembic upgrade head
```

**4. Run application**

```bash
python run.py
# or: python main.py
# or: uvicorn main:app --reload
```

## API Endpoints

### Search Flights

```bash
GET /api/v1/flights/search?origin=DEL&destination=BOM&date=2026-02-13&num_seats=1&max_hops=3
```

### Book Flight

```bash
POST /api/v1/bookings
Authorization: Bearer <user_id>
Content-Type: application/json

{
  "route_id": "uuid",
  "num_seats": 2,
  "passenger_details": [
    {
      "name": "John Doe",
      "age": 30,
      "id_type": "AADHAAR",
      "id_number": "1234-5678-9012"
    }
  ],
  "payment_method": "CREDIT_CARD"
}
```

### Fetch Booking

```bash
GET /api/v1/bookings/{booking_reference}
Authorization: Bearer <user_id>
```

### Ingest Flight (Admin)

```bash
POST /api/v1/admin/flights/ingest
Authorization: Bearer <admin_token>
Content-Type: application/json

{
  "flight_number": "6E123",
  "origin_code": "DEL",
  "dest_code": "BOM",
  "scheduled_departure_time": "08:30:00",
  "scheduled_arrival_time": "10:45:00",
  "total_seats": 180,
  "instances": [
    {
      "flight_date": "2026-02-13",
      "seats_available": 180,
      "base_price_per_seat": 4500.00,
      "status": "ACTIVE"
    }
  ]
}
```

### Payment Checker Service

The **payment checker service** keeps payment and booking status in sync with the PSP (Payment Service Provider):

1. **Fetches pending payments** from the DB.
2. **Polls the PSP** (async, concurrent) for current status and updates payment + booking (CONFIRMED/FAILED).
3. **On-demand verify**: Any client can trigger a status refresh for one payment.

**Verify payment status (fetch from PSP and update):**

```bash
POST /api/v1/payments/verify
Content-Type: application/json

{
  "payment_id": "uuid",
  "payment_reference": "psp-ref"
}
# Provide either payment_id or payment_reference.
```

**Run checker for all pending payments (admin):**

```bash
POST /api/v1/admin/payments/check?limit=500
Authorization: Bearer <admin_token>
```

**Background run (fire-and-forget):** Use `PaymentChecker(db).go(batch_size=100)` to run `check_all_pending_payments` in the background (e.g. from a scheduler or async startup). It processes all pending payments in batches until none remain.

**Dedicated container:** `make start-dev-backend` or `make start-backend` starts the API and a `payment-checker` service that runs `python run_payment_checker.py` (asyncio loop + `PaymentChecker(...).go()` in a loop until SIGTERM). Set `DATABASE_URL` and optionally `PSP_STATUS_URL` / `PSP_API_KEY` in the container env.

- **PSP client** (`gateways/psp_client.py`): Set `PSP_STATUS_URL` (and optionally `PSP_API_KEY`) in config to call the provider; otherwise returns PENDING (stub).
- **Ingest** invalidates route search cache; it does not affect payment checker.

## Testing

Unit tests use **mocked** repositories and entities; end-to-end tests hit the HTTP API with the same mocks so no real database is required.

```bash
pipenv install --dev   # or: pip install -r requirements.txt
pytest tests/ -v
```

- **Unit tests** (`tests/unit/`): `FlightSearchService`, `BookingService`, validators; repositories and entities are mocked.
- **E2E / feature tests** (`tests/e2e/`): Health and root, flight search, booking (create and fetch); API is exercised with mocked persistence.

With coverage:

```bash
pytest tests/ -v --cov=. --cov-report=term-missing
```

## Database Schema

### Key Tables

- **cities**: Airport/city information
- **flights**: Flight schedule templates
- **flight_instances**: Actual flights on specific dates
- **users**: User accounts
- **bookings**: Booking records
- **booking_segments**: Individual flight legs in a booking
- **payments**: Payment records

### Indexes

Optimized indexes for:
- Search queries (date, origin, destination)
- Booking lookups (reference, user_id)
- Inventory management (seats_available, flight_instance_id)

## Concurrency & Locking

- **Row-level locking**: `SELECT ... FOR UPDATE` on flight instances during booking
- **Transaction isolation**: READ COMMITTED (default)
- **Inventory management**: Atomic decrement with validation

## Performance Considerations

- **Search**: Recursive CTE for multi-hop routes (bounded depth)
- **Caching**: Redis route cache for search results (versioned keys, TTL); invalidation on flight ingest; optional cache-refresh worker
- **Connection pooling**: SQLAlchemy pool (size: 10, max_overflow: 20)
- **Indexes**: Composite indexes for common query patterns

## Documentation

- **[docs/DESIGN.md](docs/DESIGN.md)** — High-level design, scope, components, API summary
- **[docs/DIAGRAMS.md](docs/DIAGRAMS.md)** — Mermaid diagrams (architecture, flows, ER, sequences)
- **[docs/API_REQUESTS.md](docs/API_REQUESTS.md)** — Curl examples for all endpoints

## Development Notes

### Authentication

JWT-based auth: login/register return access tokens; use `Authorization: Bearer <token>` for protected routes. For production: consider refresh tokens, stricter expiry, and rate limiting.

### Route Caching

Redis caches search results by origin/destination/date; flight ingest invalidates affected keys. Admin endpoints support cache refresh (explicit or prioritized from invalidated/hot-stale specs).

### Payment Gateway

PSP integration is optional: set `PSP_STATUS_URL` (and `PSP_API_KEY`) for real status checks; otherwise stub returns PENDING. Add webhooks and idempotency for production.

## Production Deployment

1. Set `ENVIRONMENT=production` in `.env`
2. Use strong `SECRET_KEY` and `ADMIN_TOKEN`
3. Configure proper CORS origins
4. Set up database connection pooling
5. Enable Redis caching
6. Set up monitoring and logging
7. Configure rate limiting
8. Set up SSL/TLS

## License

MIT
