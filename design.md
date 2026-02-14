# Flight Booking System - Design Document

## 1. Entities and Relationships

### Core Entities

#### **City** (Airport)
- `id` (UUID, PK)
- `code` (VARCHAR(3), UNIQUE, indexed) - IATA code (e.g., "DEL", "BOM")
- `name` (VARCHAR(100))
- `timezone` (VARCHAR(50))
- `created_at` (TIMESTAMP)
- `updated_at` (TIMESTAMP)

#### **Flight** (Flight Schedule/Template)
- `id` (UUID, PK)
- `flight_number` (VARCHAR(10), indexed) - e.g., "6E123"
- `airline` (VARCHAR(50)) - "Indigo"
- `origin_city_id` (UUID, FK → City.id)
- `dest_city_id` (UUID, FK → City.id)
- `scheduled_departure_time` (TIME) - e.g., "08:30:00"
- `scheduled_arrival_time` (TIME)
- `duration_minutes` (INTEGER)
- `aircraft_type` (VARCHAR(50))
- `total_seats` (INTEGER)
- `created_at` (TIMESTAMP)
- `updated_at` (TIMESTAMP)

**Relationships:**
- Flight → City (origin): Many-to-One
- Flight → City (destination): Many-to-One

#### **FlightInstance** (Actual flight on a specific date)
- `id` (UUID, PK)
- `flight_id` (UUID, FK → Flight.id, indexed)
- `flight_date` (DATE, indexed) - actual date of travel
- `departure_time` (TIMESTAMP, indexed) - actual departure (flight_date + scheduled_departure_time)
- `arrival_time` (TIMESTAMP, indexed) - actual arrival
- `seats_available` (INTEGER, indexed) - current inventory
- `seats_total` (INTEGER)
- `base_price_per_seat` (DECIMAL(10,2))
- `status` (VARCHAR(20)) - ACTIVE, CANCELLED, DELAYED
- `created_at` (TIMESTAMP)
- `updated_at` (TIMESTAMP)

**Relationships:**
- FlightInstance → Flight: Many-to-One (one Flight has many FlightInstances per date)
- FlightInstance → Booking: One-to-Many (one instance can have many bookings)

**Indexes:**
- `(flight_date, origin_city_id, dest_city_id)` - for date-based searches
- `(departure_time, arrival_time)` - for time-window queries
- `(seats_available)` - for availability filtering

#### **User**
- `id` (UUID, PK)
- `username` (VARCHAR(50), UNIQUE, indexed)
- `email` (VARCHAR(255), UNIQUE, indexed)
- `encrypted_password` (VARCHAR(255))
- `full_name` (VARCHAR(100))
- `phone` (VARCHAR(20))
- `created_at` (TIMESTAMP)
- `updated_at` (TIMESTAMP)

**Relationships:**
- User → Booking: One-to-Many

#### **Booking**
- `id` (UUID, PK)
- `user_id` (UUID, FK → User.id, indexed)
- `booking_reference` (VARCHAR(20), UNIQUE, indexed) - e.g., "IN6EABC123"
- `status` (VARCHAR(20), indexed) - PENDING, CONFIRMED, CANCELLED, FAILED
- `total_amount` (DECIMAL(10,2))
- `num_seats` (INTEGER)
- `created_at` (TIMESTAMP, indexed)
- `updated_at` (TIMESTAMP)
- `expires_at` (TIMESTAMP) - for pending bookings (e.g., 15 min hold)

**Relationships:**
- Booking → User: Many-to-One
- Booking → BookingSegment: One-to-Many (for multi-leg trips)
- Booking → Payment: One-to-One

#### **BookingSegment** (One leg of a multi-leg journey)
- `id` (UUID, PK)
- `booking_id` (UUID, FK → Booking.id, indexed)
- `flight_instance_id` (UUID, FK → FlightInstance.id, indexed)
- `segment_order` (INTEGER) - 1, 2, 3 for multi-leg trips
- `num_seats` (INTEGER)
- `price_per_seat` (DECIMAL(10,2))
- `subtotal` (DECIMAL(10,2))
- `created_at` (TIMESTAMP)

**Relationships:**
- BookingSegment → Booking: Many-to-One
- BookingSegment → FlightInstance: Many-to-One

**Indexes:**
- `(booking_id, segment_order)` - for fetching all segments of a booking
- `(flight_instance_id)` - for inventory queries

#### **Payment**
- `id` (UUID, PK)
- `booking_id` (UUID, FK → Booking.id, UNIQUE, indexed)
- `amount` (DECIMAL(10,2))
- `payment_method` (VARCHAR(50)) - CREDIT_CARD, DEBIT_CARD, UPI, etc.
- `payment_reference` (VARCHAR(100), indexed) - external payment gateway ID
- `status` (VARCHAR(20), indexed) - PENDING, SUCCESS, FAILED, REFUNDED
- `transaction_id` (VARCHAR(100))
- `created_at` (TIMESTAMP)
- `updated_at` (TIMESTAMP)

**Relationships:**
- Payment → Booking: One-to-One

### Entity Summary

**Owned vs Referenced:**
- **Owned:** BookingSegment (belongs to Booking), Payment (belongs to Booking)
- **Referenced:** City (shared, referenced by Flight), Flight (shared template, referenced by FlightInstance)

**Key Relationships:**
- User → Booking (1:N)
- Booking → BookingSegment (1:N)
- BookingSegment → FlightInstance (N:1)
- FlightInstance → Flight (N:1)
- Flight → City (N:1 for origin/dest)
- Booking → Payment (1:1)

---

## 2. Schema Design (Query-Driven)

### Primary Queries to Support

#### **Q1: Search Flights (Direct + Indirect, up to 3 hops)**
```sql
-- Find all routes from origin to destination on a given date
-- Must support: direct flights, 1-stop, 2-stop, 3-stop
-- Filter: same-day travel, seats available >= requested
-- Sort: by price, then by total duration
```

**Indexes needed:**
- `FlightInstance(flight_date, origin_city_id)` - start point
- `FlightInstance(dest_city_id, flight_date)` - end point
- `FlightInstance(departure_time, arrival_time)` - time windows
- `FlightInstance(seats_available)` - availability filter

**Query pattern:** Recursive CTE (as discussed earlier)

#### **Q2: Book Flight (with inventory lock)**
```sql
-- 1. Lock FlightInstance row
-- 2. Check seats_available >= requested_seats
-- 3. Decrement seats_available
-- 4. Create Booking + BookingSegments
-- 5. Create Payment record
```

**Indexes needed:**
- `FlightInstance(id)` - for row-level locking (PK)
- `Booking(user_id, created_at)` - user's booking history
- `Booking(booking_reference)` - lookup by reference

**Concurrency:** Row-level locking (`SELECT ... FOR UPDATE`)

#### **Q3: Fetch Booking**
```sql
-- Get booking by reference or ID
-- Include all segments and payment status
```

**Indexes needed:**
- `Booking(booking_reference)` - primary lookup
- `BookingSegment(booking_id)` - join to segments

#### **Q4: Ingest Flight (Admin)**
```sql
-- Insert/update FlightInstance for a given date
-- Bulk insert for multiple dates
```

**Indexes needed:**
- `FlightInstance(flight_id, flight_date)` - uniqueness check

### Schema Optimizations

#### **Denormalization for Performance:**
- `FlightInstance.departure_time` / `arrival_time` (TIMESTAMP) - precomputed from `flight_date + scheduled_departure_time` to avoid joins in search queries
- `Booking.total_amount` - sum of segment subtotals (avoid aggregation on read)

#### **Soft Deletes:**
- Add `deleted_at` (TIMESTAMP, nullable) to:
  - `FlightInstance` (cancelled flights)
  - `Booking` (cancelled bookings)
- Use `WHERE deleted_at IS NULL` in queries
- Index: `(deleted_at)` where needed

#### **Audit Trail:**
- `created_at`, `updated_at` on all tables
- Consider separate `audit_log` table for critical operations (booking status changes, payment updates)

#### **Versioning:**
- `FlightInstance` - no versioning needed (immutable once created)
- `Booking` - track status changes via `updated_at` + status history table (optional)

### Index Strategy

**High-frequency queries (search):**
```sql
CREATE INDEX idx_flight_instance_search_origin 
  ON flight_instances(flight_date, origin_city_id, seats_available) 
  WHERE deleted_at IS NULL AND status = 'ACTIVE';

CREATE INDEX idx_flight_instance_search_dest 
  ON flight_instances(flight_date, dest_city_id) 
  WHERE deleted_at IS NULL AND status = 'ACTIVE';

CREATE INDEX idx_flight_instance_time 
  ON flight_instances(departure_time, arrival_time);
```

**Booking queries:**
```sql
CREATE INDEX idx_booking_user 
  ON bookings(user_id, created_at DESC);

CREATE INDEX idx_booking_reference 
  ON bookings(booking_reference);

CREATE INDEX idx_booking_segment_flight 
  ON booking_segments(flight_instance_id);
```

**Concurrency (inventory):**
```sql
-- PK index on flight_instances.id (for row locking)
-- No additional index needed for locking
```

---

## 3. API Contracts

### **3.1 Search Flights**

**Endpoint:** `GET /api/v1/flights/search`

**Query Parameters:**
- `origin` (string, required) - City code (e.g., "DEL")
- `destination` (string, required) - City code (e.g., "BOM")
- `date` (string, required) - ISO 8601 date (YYYY-MM-DD)
- `num_seats` (integer, optional, default=1) - Number of seats required
- `max_hops` (integer, optional, default=3) - Maximum number of segments (1=direct, 2=1-stop, etc.)

**Response:**
```json
{
  "success": true,
  "data": {
    "routes": [
      {
        "route_id": "uuid",
        "segments": [
          {
            "flight_instance_id": "uuid",
            "flight_number": "6E123",
            "origin": {
              "code": "DEL",
              "name": "Delhi"
            },
            "destination": {
              "code": "BOM",
              "name": "Mumbai"
            },
            "departure_time": "2026-02-13T08:30:00Z",
            "arrival_time": "2026-02-13T10:45:00Z",
            "duration_minutes": 135,
            "seats_available": 45
          }
        ],
        "total_duration_minutes": 135,
        "total_price": 4500.00,
        "num_segments": 1
      }
    ],
    "total_routes": 15
  },
  "meta": {
    "search_time_ms": 45,
    "max_hops_searched": 3
  }
}
```

**Error Responses:**
- `400 Bad Request`: Invalid parameters (invalid date format, invalid city code, num_seats < 1)
- `404 Not Found`: Origin or destination city not found
- `500 Internal Server Error`: Database error

**Validation:**
- `origin` and `destination` must be valid 3-letter IATA codes
- `date` must be today or future date
- `num_seats` must be 1-9
- `max_hops` must be 1-4

---

### **3.2 Book Flight**

**Endpoint:** `POST /api/v1/bookings`

**Headers:**
- `Authorization: Bearer <token>` (required)

**Request Body:**
```json
{
  "route_id": "uuid",  // from search response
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

**Response:**
```json
{
  "success": true,
  "data": {
    "booking_id": "uuid",
    "booking_reference": "IN6EABC123",
    "status": "PENDING",
    "total_amount": 9000.00,
    "num_seats": 2,
    "segments": [
      {
        "flight_number": "6E123",
        "origin": "DEL",
        "destination": "BOM",
        "departure_time": "2026-02-13T08:30:00Z",
        "arrival_time": "2026-02-13T10:45:00Z"
      }
    ],
    "expires_at": "2026-02-13T10:15:00Z",
    "payment": {
      "payment_id": "uuid",
      "status": "PENDING",
      "payment_url": "https://payment-gateway.com/pay/xyz"
    }
  }
}
```

**Error Responses:**
- `400 Bad Request`: Invalid route_id, insufficient seats, invalid passenger details
- `401 Unauthorized`: Missing or invalid auth token
- `409 Conflict`: Seats no longer available (concurrent booking)
- `422 Unprocessable Entity`: Route expired or invalid
- `500 Internal Server Error`: Database error, payment gateway error

**Validation:**
- `route_id` must exist and be valid
- `num_seats` must match passenger_details length
- All passenger details must be valid
- Route must not be expired

---

### **3.3 Fetch Booking**

**Endpoint:** `GET /api/v1/bookings/{booking_reference}`

**Headers:**
- `Authorization: Bearer <token>` (required)

**Response:**
```json
{
  "success": true,
  "data": {
    "booking_id": "uuid",
    "booking_reference": "IN6EABC123",
    "status": "CONFIRMED",
    "user_id": "uuid",
    "total_amount": 9000.00,
    "num_seats": 2,
    "created_at": "2026-02-13T10:00:00Z",
    "segments": [
      {
        "segment_id": "uuid",
        "flight_number": "6E123",
        "origin": {
          "code": "DEL",
          "name": "Delhi"
        },
        "destination": {
          "code": "BOM",
          "name": "Mumbai"
        },
        "departure_time": "2026-02-13T08:30:00Z",
        "arrival_time": "2026-02-13T10:45:00Z",
        "price_per_seat": 4500.00
      }
    ],
    "payment": {
      "payment_id": "uuid",
      "status": "SUCCESS",
      "amount": 9000.00,
      "payment_method": "CREDIT_CARD",
      "transaction_id": "TXN123456",
      "paid_at": "2026-02-13T10:05:00Z"
    }
  }
}
```

**Error Responses:**
- `401 Unauthorized`: Missing or invalid auth token
- `403 Forbidden`: Booking belongs to different user
- `404 Not Found`: Booking not found
- `500 Internal Server Error`: Database error

---

### **3.4 Ingest Flight (Admin)**

**Endpoint:** `POST /api/v1/admin/flights/ingest`

**Headers:**
- `Authorization: Bearer <admin_token>` (required)
- `Content-Type: application/json`

**Request Body:**
```json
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
    },
    {
      "flight_date": "2026-02-14",
      "seats_available": 180,
      "base_price_per_seat": 4500.00,
      "status": "ACTIVE"
    }
  ]
}
```

**Response:**
```json
{
  "success": true,
  "data": {
    "flight_id": "uuid",
    "instances_created": 2,
    "instances": [
      {
        "flight_instance_id": "uuid",
        "flight_date": "2026-02-13",
        "status": "ACTIVE"
      }
    ]
  }
}
```

**Error Responses:**
- `400 Bad Request`: Invalid flight data, duplicate flight instances
- `401 Unauthorized`: Missing or invalid admin token
- `404 Not Found`: Origin or destination city not found
- `500 Internal Server Error`: Database error

**Validation:**
- Flight number format must be valid
- City codes must exist
- Flight dates must be future dates
- No duplicate instances for same flight + date

---

## 4. Edge Cases and Error Handling

### **4.1 Concurrent Bookings**

**Problem:** Multiple users try to book the last N seats simultaneously.

**Solution:**
- Use **row-level locking** (`SELECT ... FOR UPDATE`) on `FlightInstance`
- Transaction isolation: `READ COMMITTED` or `REPEATABLE READ`
- Check `seats_available >= requested_seats` inside locked transaction
- Return `409 Conflict` if seats insufficient after lock

**Implementation:**
```sql
BEGIN;
SELECT * FROM flight_instances WHERE id = $id FOR UPDATE;
-- Check seats_available
-- Update seats_available
COMMIT;
```

**Fallback:** If lock timeout occurs, retry with exponential backoff (max 3 retries).

---

### **4.2 Missing or Invalid Data**

**Search:**
- Invalid city code → `400 Bad Request` with message "Invalid origin/destination code"
- No flights found → Return empty `routes` array (not an error)
- Past date → `400 Bad Request` "Date must be today or future"

**Booking:**
- Invalid `route_id` → `422 Unprocessable Entity` "Route not found or expired"
- Route expired (past departure) → `422` "Cannot book past flights"
- Insufficient seats → `409 Conflict` "Seats no longer available"

**Fetch Booking:**
- Invalid `booking_reference` → `404 Not Found`
- User mismatch → `403 Forbidden` "Access denied"

---

### **4.3 Payment Failures**

**Scenarios:**
1. Payment gateway timeout → Mark payment as `FAILED`, booking as `FAILED`, release inventory
2. Payment succeeds but DB update fails → Use idempotent payment webhook to reconcile
3. Partial payment → Not supported (all-or-nothing)

**Flow:**
```
Booking created (PENDING) → Payment initiated (PENDING)
  → Payment success → Booking CONFIRMED
  → Payment failure → Booking FAILED, inventory released
```

**Idempotency:** Use `payment_reference` (gateway transaction ID) to prevent duplicate payments.

---

### **4.4 Booking Expiration**

**Problem:** User creates booking but doesn't complete payment within time window.

**Solution:**
- Set `expires_at = created_at + 15 minutes` for PENDING bookings
- Background job (cron) marks expired bookings as `FAILED` and releases inventory
- On fetch, check `expires_at` and return appropriate status

**Query:**
```sql
UPDATE bookings 
SET status = 'FAILED', updated_at = NOW()
WHERE status = 'PENDING' 
  AND expires_at < NOW();
```

---

### **4.5 Database Failures**

**Retry Strategy:**
- Transient errors (connection timeout, deadlock) → Retry with exponential backoff
- Permanent errors (constraint violation) → Return error immediately
- Use connection pooling to handle connection failures gracefully

**Circuit Breaker:** If DB error rate > threshold, temporarily reject requests with `503 Service Unavailable`.

---

## 5. Implementation Details

### **5.1 Code Structure**

```
src/
├── models/              # Database models/entities
│   ├── city.py
│   ├── flight.py
│   ├── flight_instance.py
│   ├── booking.py
│   ├── booking_segment.py
│   ├── payment.py
│   └── user.py
├── repositories/        # Data access layer
│   ├── flight_repository.py
│   ├── booking_repository.py
│   └── payment_repository.py
├── services/           # Business logic
│   ├── flight_search_service.py
│   ├── booking_service.py
│   └── payment_service.py
├── controllers/        # API handlers
│   ├── flight_controller.py
│   ├── booking_controller.py
│   └── admin_controller.py
├── schemas/            # Request/response schemas (Pydantic)
│   ├── flight_schemas.py
│   ├── booking_schemas.py
│   └── error_schemas.py
├── database/           # DB connection, migrations
│   ├── connection.py
│   ├── migrations/
│   └── indexes.sql
├── utils/
│   ├── validators.py
│   └── errors.py
└── main.py             # FastAPI/Flask app entry
```

---

### **5.2 Key Classes/Modules**

#### **FlightSearchService**
```python
class FlightSearchService:
    def search_flights(
        self, 
        origin: str, 
        dest: str, 
        date: date, 
        num_seats: int,
        max_hops: int = 3
    ) -> List[Route]:
        """
        Execute recursive CTE query to find all routes.
        Returns sorted list of routes (by price, then duration).
        """
        # Build recursive CTE query
        # Execute with proper indexes
        # Transform DB results to Route objects
        pass
```

#### **BookingService**
```python
class BookingService:
    def create_booking(
        self, 
        user_id: UUID, 
        route_id: UUID, 
        num_seats: int,
        passenger_details: List[Passenger]
    ) -> Booking:
        """
        Atomic booking creation:
        1. Lock FlightInstance rows
        2. Validate availability
        3. Create Booking + BookingSegments
        4. Decrement inventory
        5. Create Payment record
        """
        with db.transaction():
            # Lock and validate
            # Create booking
            # Release lock on commit
            pass
    
    def fetch_booking(self, booking_reference: str, user_id: UUID) -> Booking:
        """Fetch booking with all segments and payment."""
        pass
```

#### **FlightRepository**
```python
class FlightRepository:
    def search_routes(
        self, 
        origin_id: UUID, 
        dest_id: UUID, 
        date: date,
        num_seats: int,
        max_hops: int
    ) -> List[Dict]:
        """Execute recursive CTE query."""
        pass
    
    def lock_flight_instance(self, instance_id: UUID) -> FlightInstance:
        """SELECT ... FOR UPDATE"""
        pass
    
    def decrement_inventory(
        self, 
        instance_id: UUID, 
        num_seats: int
    ) -> bool:
        """UPDATE seats_available"""
        pass
```

#### **BookingRepository**
```python
class BookingRepository:
    def create_booking(
        self, 
        booking: Booking, 
        segments: List[BookingSegment]
    ) -> Booking:
        """Insert booking and segments in transaction."""
        pass
    
    def get_booking_by_reference(
        self, 
        reference: str
    ) -> Optional[Booking]:
        """Fetch with segments and payment."""
        pass
```

---

### **5.3 Database Connection & Pooling**

**Connection Pool:**
- Use SQLAlchemy/asyncpg with connection pooling
- Pool size: `min=5, max=20` per instance
- With multiple app instances, total connections < DB max_connections

**Transaction Management:**
- Use context managers for transactions
- Ensure proper rollback on exceptions
- Set isolation level: `READ COMMITTED` (default) or `REPEATABLE READ` for booking

---

### **5.4 Caching Strategy**

**Cache Layer (Redis):**
- **Search results:** Cache popular routes (origin-dest-date) for 5 minutes
  - Key: `flight_search:{origin}:{dest}:{date}:{num_seats}`
  - Invalidate on flight ingestion/update
- **City lookup:** Cache city code → city_id mapping (TTL: 1 hour)
- **Booking:** Don't cache (real-time data)

**Cache Invalidation:**
- On `IngestFlight`: Invalidate affected search cache keys
- On `BookFlight`: Invalidate search cache for affected dates/routes

---

### **5.5 Monitoring & Observability**

**Metrics to Track:**
- Search latency (p50, p90, p99)
- Booking latency (p50, p90, p99)
- Search success rate
- Booking success rate (vs failures)
- Inventory lock contention (deadlock count)
- Cache hit rate

**Logging:**
- Log all API requests (with request_id for tracing)
- Log booking creation/failures
- Log payment status changes
- Log DB query performance (slow queries > 100ms)

---

## 6. Scalability Considerations

### **Horizontal Scaling**
- **Read replicas:** Route search queries to read replicas
- **Write to primary:** All booking/payment writes go to primary
- **Load balancer:** Distribute search requests across app instances

### **Database Sharding** (Future)
- Shard by `flight_date` (if needed for very large scale)
- Or shard by `origin_city_id` (geographic sharding)

### **Rate Limiting**
- Per-user rate limits: 10 searches/min, 5 bookings/min
- Global rate limits: 3K RPS search, 300 RPS booking

---

## Summary

**Entities:** City, Flight, FlightInstance, User, Booking, BookingSegment, Payment

**Key Relationships:** User→Booking (1:N), Booking→Segment (1:N), Segment→FlightInstance (N:1)

**Query Strategy:** Recursive CTE in Postgres for multi-hop search, row-level locking for inventory

**API Contracts:** Search, Book, Fetch Booking, Ingest Flight (with clear request/response schemas)

**Error Handling:** Concurrent bookings (409), invalid data (400/422), payment failures (idempotent webhooks)

**Implementation:** Service layer for business logic, Repository layer for data access, Controllers for API handling
