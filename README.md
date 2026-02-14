# Flight Booking System

A production-ready flight booking system API built with FastAPI and PostgreSQL.

## Features

- **Flight Search**: Direct and indirect flights (up to 3-4 hops)
- **Booking**: Atomic booking with inventory locking
- **Payment Integration**: Payment tracking and status management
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
├── alembic.ini             # Alembic config
├── api/                    # API routes and dependencies
│   ├── routes/             # Route handlers
│   └── dependencies.py     # Auth, DB dependencies
├── config.py               # Application configuration
├── database/               # Database setup (connection/session)
│   ├── connection.py       # DB connection and session
│   └── (schema managed by Alembic)
├── models/                 # SQLAlchemy models
├── repositories/           # Data access layer
├── schemas/                # Pydantic schemas
├── services/               # Business logic
├── utils/                  # Utilities (errors, validators)
├── main.py                 # FastAPI application
├── Pipfile                 # Pipenv dependencies
├── Pipfile.lock            # Locked versions
└── requirements.txt       # pip fallback
```

## Setup

### 1. Install Dependencies

**Using Pipenv (recommended):**

```bash
pipenv install
pipenv shell   # optional: activate the virtualenv
```

**Or using pip:**

```bash
pip install -r requirements.txt
```

### 2. Configure Environment

Copy `.env.example` to `.env` and update values:

```bash
cp .env.example .env
```

Update `.env` with your database credentials and secrets.

### 3. Setup Database

Create PostgreSQL database:

```sql
CREATE DATABASE flight_booking_db;
```

Run migrations (Alembic):

```bash
alembic upgrade head
```

### 4. Run Application

```bash
python main.py
```

Or with uvicorn:

```bash
uvicorn main:app --reload
```

API will be available at `http://localhost:8000`

API documentation: `http://localhost:8000/docs`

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
- **Caching**: Redis for popular search results (to be implemented)
- **Connection pooling**: SQLAlchemy pool (size: 10, max_overflow: 20)
- **Indexes**: Composite indexes for common query patterns

## Development Notes

### Authentication

Currently uses simplified token-based auth (user_id in Bearer token). In production:
- Implement JWT tokens
- Add proper user authentication endpoints
- Implement password hashing (bcrypt)

### Route Caching

The booking endpoint currently has a placeholder for route data. In production:
- Cache search results with Redis
- Use route_id to retrieve cached route data
- Implement cache invalidation on flight updates

### Payment Gateway

Payment integration is stubbed. In production:
- Integrate with payment gateway (Razorpay, Stripe, etc.)
- Implement webhook handlers for payment status updates
- Add idempotency checks

## Testing

```bash
# Run tests (when implemented)
pytest tests/
```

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
