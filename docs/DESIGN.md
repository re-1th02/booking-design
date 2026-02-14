# Flight Booking System — Design Document

Reference artifact for implementation and onboarding. Capture as of current codebase state.

**Diagrams:** See [DIAGRAMS.md](./DIAGRAMS.md) for data flows, UML-style class/ER diagrams, sequence diagrams, state diagrams, and deployment (all in Mermaid).

---

## 1. Problem statement and agreed scope

**Problem:** Provide a production-ready API for an airline (Indigo-style) that allows users to search flights (direct + multi-hop), create bookings with seat inventory consistency, and complete payment flows—with low latency for search and correct handling of expiry and failures.

**Agreed scope (in):**
- **Flight search:** Direct and multi-hop routes (up to 3–4 hops), sort by cheapest or fastest; optional Redis cache for hot searches.
- **Booking:** Atomic create with row-level lock on flight instances, decrement `seats_available`, create booking + segments + payment record; booking expires after 15 minutes if unpaid.
- **Payment:** Track payment status (PENDING/CONFIRMED/FAILED); webhook and on-demand verify; sync with external PSP when configured.
- **Inventory integrity:** On booking failure (payment FAILED or expiry), release seats: recalculate `seats_available` from CONFIRMED bookings only (lock row then recompute).
- **Expiry handling:** Bookings placed in 10s Redis expiry windows by `expires_at`; worker processes expired windows (mark FAILED, recalc seats); payment failures also record booking in failed window for visibility.
- **Route cache:** Redis cache for “top 10 cheapest / fastest” per search key; versioned invalidation on flight ingest; refresh of invalidated or hot-stale specs via admin or background worker.
- **Admin:** Flight ingest (invalidate affected route cache), payment check, cache refresh (explicit and prioritized).

**Out of scope (explicitly not in):**
- Full payment gateway integration (stub or external PSP status URL).
- Cancellation/refund flows.
- Email/notifications.

---

## 2. HLD summary: components and roles

**Components:**

| Component | Role |
|-----------|------|
| **App (FastAPI)** | HTTP API: auth, users, flight search, bookings, payments, admin. Uses DB + Redis (route cache). |
| **PostgreSQL** | Source of truth: users, cities, flights, flight_instances, bookings, booking_segments, payments. |
| **Redis** | (1) Route search cache (versioned keys, TTL). (2) Expiry windows (10s buckets of booking IDs by expiry). (3) Optional failed-bookings tracking. |
| **Cache-refresh worker** | Refreshes invalidated or outdated search routes: reads Redis for specs to warm, runs route search, writes cache. Can also run expiry processor in same process (configurable). |
| **Expiry-processor worker** | Every 10s: reads Redis expiry windows (range so no block missed), for each expired PENDING booking marks FAILED and recalculates `seats_available` (lock + recalc) per flight instance. |
| **Payment-checker worker** | Fetches pending payments, queries PSP for status, updates payment/booking and optionally records failed bookings in Redis. |

**Data flow (summary):**
- Search: API → FlightController → (optional RedisRouteCache) → FlightRepository.search_routes → DB.
- Create booking: API → BookingController → BookingService (lock instances → create booking/segments → decrement inventory → create payment) → DB; booking ID added to Redis expiry window.
- Payment FAILED / expiry: PaymentService or ExpiryWindowProcessor updates booking to FAILED, recalculates seats (FlightRepository.lock_and_recalculate_seats), optionally adds to failed window in Redis.

---

## 3. LLD: entities, schema, API contracts, key flows

### 3.1 Entities and schema (field types)

**Core entities (PostgreSQL):**

- **User:** id (UUID), username, email, encrypted_password, full_name, phone, created_at, updated_at.
- **City:** id (UUID), code (IATA 3), name, timezone.
- **Flight:** id (UUID), flight_number, origin_city_code (FK cities.code), dest_city_code, scheduled_departure_time (Time), scheduled_arrival_time, duration_minutes, total_seats, cost_per_seat.
- **FlightInstance:** id (UUID), flight_id (FK), flight_date (Date), departure_time (timestamptz), arrival_time (timestamptz), seats_available (int), seats_total (int), base_price_per_seat (Numeric), status (e.g. ACTIVE).
- **Booking:** id (UUID), user_id (FK), booking_reference (unique string), status (Enum: PENDING, FAILED, CANCELED, CONFIRMED), total_amount, booking_details (JSONB), num_seats, expires_at (timestamptz).
- **BookingSegment:** id (UUID), booking_id (FK), flight_instance_id (FK), segment_order, num_seats, price_per_seat, subtotal.
- **Payment:** id (UUID), booking_id (FK, 1:1), amount, payment_method, payment_reference (external ID), payment_details (JSONB), status (Enum: PENDING, FAILED, CANCELED, CONFIRMED), transaction_id.

**Redis structures:**

- **Route cache:** Key `route_search:v{version}:{origin}:{dest}:{date}:{num_seats}:{max_hops}:{sort_by}`; value JSON list of route dicts; TTL 24h. Version key `route_search:version`; sets for published specs, access scores (ZSET), invalidated specs.
- **Expiry windows:** Key `expiry_window:{window_id}` with `window_id = int(expires_at.timestamp()) // 10`; value list of booking_id (RPUSH). Lookback 90 windows (15 min).

### 3.2 API contracts (summary)

- **GET /health** — Health check.
- **POST /api/v1/auth/login** — Form: username, password → JWT.
- **POST /api/v1/auth/register** — JSON: username, email, password, full_name?, phone? → user + JWT.
- **GET /api/v1/users/me** — JWT → current user.
- **GET /api/v1/flights/search** — Query: origin, destination, date, num_seats?, max_hops?, sort_by? → routes + meta (search_time_ms, max_hops_searched, sort_by).
- **POST /api/v1/bookings** — JWT + JSON: route_id, num_seats, passenger_details[], payment_method → booking + payment stub.
- **GET /api/v1/bookings/{booking_reference}** — JWT → booking details (status, segments, payment).
- **POST /api/v1/payments/verify** — JSON: payment_id or payment_reference → PSP status sync result.
- **POST /api/v1/admin/flights/ingest** — Admin token + JSON: flight + instances → ingest; invalidate route cache for affected keys.
- **POST /api/v1/admin/payments/check** — Admin; query param limit → run pending payment sync.
- **POST /api/v1/admin/cache/refresh** — Admin + JSON: searches[], batch_size?, use_threads?, max_workers? → warm cache for given specs.
- **POST /api/v1/admin/cache/refresh/prioritized** — Admin; query limit_invalidated, limit_hot_stale → refresh from Redis invalidated + hot-stale specs.

### 3.3 Key flows

**Create booking (happy path):**
1. Validate passenger count vs num_seats; validate route has segments.
2. For each segment: lock flight_instance (SELECT FOR UPDATE), validate ACTIVE, seats_available >= num_seats, not past departure.
3. Generate booking_reference; create Booking (PENDING, expires_at = now + 15 min); create BookingSegments; decrement seats_available per instance; create Payment (PENDING); commit.
4. Add booking_id to Redis expiry window for expires_at (10s bucket).
5. Return booking + payment info.

**Expiry processing (worker):**
1. Get expired window range: latest = (now - 10s) // 10, oldest = latest - 90.
2. For each window_id from latest down to oldest: fetch_and_clear_window → list of booking_ids.
3. For each booking_id: load booking; if PENDING and expires_at < now, for each distinct flight_instance in segments call lock_and_recalculate_seats(instance_id), then update_booking_status(FAILED).

**Seat recalc (on failure/expiry):**
1. Lock flight_instance row (FOR UPDATE).
2. Sum(booking_segments.num_seats) for that instance where booking.status = CONFIRMED.
3. Set seats_available = seats_total - sum; commit.

**Route cache invalidation (flight ingest):**
1. Invalidate keys matching origin/dest/date patterns (direct and wildcard for multi-hop); set short TTL (e.g. 30s) instead of delete.
2. Record affected specs in invalidated set for prioritized refresh.

---

## 4. Edge cases and error handling

- **Double release of seats:** Idempotent by design: recalc uses only CONFIRMED bookings; after marking booking FAILED, next recalc does not count it. Optional Redis “inventory_released” key per booking to skip duplicate release in same process.
- **Expiry worker slow / missed windows:** Process a range of windows (latest minus lookback) each run so no 10s block is permanently skipped.
- **Redis down:** Route cache and expiry windows degrade: search uses DB only; expiry can be driven by DB-only expiry job; lazy connection retry for Redis clients.
- **Booking create fails after decrement:** Single transaction: lock → create → decrement → payment → commit; on any exception rollback.
- **Payment webhook duplicate:** Idempotent: update payment status and booking status only when applicable; already-processed payment can return success without re-applying.
- **Invalid route_id / past flight / inactive instance:** Validated under lock; raise InvalidRouteError or InsufficientSeatsError with appropriate HTTP status (422/409).
- **Fetch booking other user:** 403 Forbidden.
- **Expired booking fetch:** Can return 422 BookingExpiredError or still return data with status FAILED depending on product choice (documented in API).

---

## 5. Key trade-offs

| Decision | Choice | Considered alternative | Why |
|----------|--------|------------------------|-----|
| **Route cache invalidation** | Version bump + soft expire (TTL) for affected keys | Hard delete of matching keys | Simpler; old keys expire; no scan-delete race; version prevents reading stale. |
| **Expiry granularity** | 10s windows in Redis, worker every 10s | Per-booking scheduler or DB cron only | Bounded load; catch-up by processing window range; no per-booking timers. |
| **Seat release on failure** | Recalculate from CONFIRMED sum (lock row) | Increment by num_seats | Recalc is correct under any drift and idempotent; lock avoids races. |
| **Route search refresh** | Prioritized: invalidated first, then hot-stale by access score | FIFO or random | Warms most impactful and recently invalidated entries first. |
| **Booking create transaction** | Single DB transaction (lock → create → decrement → payment → commit) | Saga / outbox | Simplicity and strong consistency; single DB. |
| **Redis connection** | Lazy connect + retry on use | Fail fast at startup | Workers can start before Redis; transient Redis failure recovers. |
| **Payment checker** | Separate process + optional PSP URL | In-app only or queue-based | Clear separation; same code path for webhook and polling. |
| **Auth for booking** | JWT (user id in token) | Sessions / API keys | Stateless; easy to pass user context to services. |

---

*Document generated as design reference; update when scope or architecture changes.*
