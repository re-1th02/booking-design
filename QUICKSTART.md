# Quick Start Guide

## Prerequisites

- Python 3.8+
- PostgreSQL 12+ (for local/dev without Docker)
- Docker + Docker Compose (for containerized deployment)
- pip

## Setup Steps

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your database credentials
```

Update `.env`:
```
DATABASE_URL=postgresql://user:password@localhost:5432/flight_booking_db
SECRET_KEY=your-secret-key-here
ADMIN_TOKEN=your-admin-token-here
```

### 3. Create Database

```sql
CREATE DATABASE flight_booking_db;
```

### 4. Run Migrations (with Alembic)

Create and apply the initial schema + seed sample data:

```bash
alembic upgrade head
```

For future schema changes:

```bash
alembic revision -m "add new feature" --autogenerate
alembic upgrade head
```

### 5. Run Application (local)

```bash
python run.py
```

Or:
```bash
uvicorn main:app --reload
```

### 6. Run with Docker

Build image and start the stack (app + PostgreSQL + Redis + workers):

```bash
make image
make start-dev-backend
```

The API will be available at `http://localhost:8000`.

## Testing the API

### 1. Search Flights

```bash
curl "http://localhost:8000/api/v1/flights/search?origin=DEL&destination=BOM&date=2026-02-13&num_seats=1&max_hops=3"
```

### 2. Create Booking

First, you need a user_id. For testing, use the test user created in sample data:
- User ID: Check database `users` table

```bash
curl -X POST "http://localhost:8000/api/v1/bookings" \
  -H "Authorization: Bearer <user_id>" \
  -H "Content-Type: application/json" \
  -d '{
    "route_id": "<route_id_from_search>",
    "num_seats": 1,
    "passenger_details": [
      {
        "name": "John Doe",
        "age": 30,
        "id_type": "AADHAAR",
        "id_number": "1234-5678-9012"
      }
    ],
    "payment_method": "CREDIT_CARD"
  }'
```

### 3. Fetch Booking

```bash
curl "http://localhost:8000/api/v1/bookings/<booking_reference>" \
  -H "Authorization: Bearer <user_id>"
```

### 4. Ingest Flight (Admin)

```bash
curl -X POST "http://localhost:8000/api/v1/admin/flights/ingest" \
  -H "Authorization: Bearer <admin_token>" \
  -H "Content-Type: application/json" \
  -d '{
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
  }'
```

## API Documentation

Once the server is running, visit:
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

## Project Structure

```
cred/
├── api/                    # API routes
│   ├── routes/
│   │   ├── flight.py      # Flight search endpoint
│   │   ├── booking.py     # Booking endpoints
│   │   └── admin.py       # Admin endpoints
│   └── dependencies.py    # Auth dependencies
├── models/                 # SQLAlchemy models
├── repositories/          # Data access layer
├── services/              # Business logic
├── schemas/               # Pydantic schemas
├── database/              # DB setup & migrations
├── utils/                 # Utilities
├── main.py                # FastAPI app
├── config.py              # Configuration
└── requirements.txt       # Dependencies
```

## Key Features

✅ Flight search (direct + indirect up to 3 hops)  
✅ Atomic booking with inventory locking  
✅ Payment tracking  
✅ Admin flight ingestion  
✅ Error handling & validation  
✅ Database migrations  
✅ API documentation (Swagger/ReDoc)  

## Next Steps

1. **Authentication**: Implement proper JWT authentication
2. **Caching**: Add Redis caching for search results
3. **Payment Gateway**: Integrate real payment gateway
4. **Testing**: Add unit and integration tests
5. **Monitoring**: Add logging and metrics
6. **Deployment**: Configure for production deployment
