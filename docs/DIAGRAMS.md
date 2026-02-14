# Flight Booking System — Diagrams

All diagrams use [Mermaid](https://mermaid.js.org/) syntax. Render in GitHub, GitLab, or any Mermaid-capable viewer.

---

## 1. High-level architecture (components)

```mermaid
flowchart TB
    subgraph Clients
        API_Client[API Client]
        Admin_Client[Admin Client]
    end

    subgraph App["App (FastAPI)"]
        Auth[Auth API]
        Users[Users API]
        Flights[Flights API]
        Bookings[Bookings API]
        Payments[Payments API]
        Admin_API[Admin API]
    end

    subgraph Workers
        CacheRefresh[Cache-Refresh Worker]
        ExpiryProc[Expiry-Processor Worker]
        PaymentChecker[Payment-Checker Worker]
    end

    subgraph Data
        PostgreSQL[(PostgreSQL)]
        Redis[(Redis)]
    end

    subgraph External
        PSP[PSP / Payment Gateway]
    end

    API_Client --> Auth & Users & Flights & Bookings & Payments
    Admin_Client --> Admin_API
    App --> PostgreSQL & Redis
    CacheRefresh --> PostgreSQL & Redis
    ExpiryProc --> PostgreSQL & Redis
    PaymentChecker --> PostgreSQL & Redis
    PaymentChecker -.->|status check| PSP
```

---

## 2. Deployment (containers)

```mermaid
flowchart LR
    subgraph Docker
        App[cred_app<br/>:8000]
        DB[(cred_db<br/>:5432)]
        Redis[(cred_redis<br/>:6379)]
        CacheRefresh[cred_cache_refresh]
        ExpiryProc[cred_expiry_processor]
        PaymentChecker[cred_payment_checker]
    end

    App --> DB & Redis
    CacheRefresh --> DB & Redis
    ExpiryProc --> DB & Redis
    PaymentChecker --> DB & Redis
```

---

## 3. Data flow: Flight search (with optional cache)

```mermaid
flowchart LR
    A[Client] -->|GET /flights/search| B[FlightController]
    B --> C{FlightSearchService}
    C --> D{RedisRouteCache<br/>get_route_search}
    D -->|hit| E[Return cached routes]
    D -->|miss| F[FlightRepository.search_routes]
    F --> G[(PostgreSQL)]
    G --> H[Routes]
    H --> I[RedisRouteCache.set_route_search]
    I --> J[(Redis)]
    C --> K[Return routes + meta]
    E --> K
    K --> A
```

---

## 4. Data flow: Create booking

```mermaid
flowchart TB
    A[Client] -->|POST /bookings| B[BookingController]
    B --> C[BookingService.create_booking]
    C --> D[Lock flight instances<br/>FOR UPDATE]
    D --> E[Validate: ACTIVE, seats, not past]
    E --> F[Create Booking + Segments]
    F --> G[Decrement seats_available]
    G --> H[Create Payment PENDING]
    H --> I[Commit]
    I --> J[Add booking_id to Redis<br/>expiry_window]
    J --> K[Return booking + payment]
    K --> A
```

---

## 5. Data flow: Payment FAILED / Expiry → seat recalc

```mermaid
flowchart TB
    subgraph PaymentPath["Payment FAILED path"]
        W1[Webhook / PaymentChecker] --> W2[PaymentService.process_webhook]
        W2 --> W3[Update payment → FAILED]
        W3 --> W4[Update booking → FAILED]
        W4 --> W5[Optional: add to Redis failed window]
    end

    subgraph ExpiryPath["Expiry path"]
        E1[Expiry-Processor every 10s] --> E2[Redis: fetch expired windows]
        E2 --> E3[For each booking_id]
        E3 --> E4[Load booking; if PENDING and expired]
        E4 --> E5[Lock flight_instance; recalc seats]
        E5 --> E6[Update booking → FAILED]
    end

    subgraph Recalc["Seat recalc (both paths)"]
        R1[FlightRepository.lock_and_recalculate_seats]
        R2[SUM segments for CONFIRMED only]
        R3[seats_available = seats_total - sum]
        R1 --> R2 --> R3
    end

    W4 --> Recalc
    E5 --> Recalc
```

---

## 6. Data flow: Cache refresh (invalidated / hot-stale)

```mermaid
flowchart LR
    A[Cache-Refresh Worker] --> B[Redis: get_refresh_specs]
    B --> C[Invalidated set first<br/>then hot-stale by access score]
    C --> D[RouteSearchRefreshService.refresh_searches]
    D --> E[FlightRepository.search_routes]
    E --> F[(PostgreSQL)]
    F --> G[RedisRouteCache.set_route_search]
    G --> H[(Redis)]
```

---

## 7. Entity relationship (domain model)

```mermaid
erDiagram
    User ||--o{ Booking : "has"
    City ||--o{ Flight : "origin"
    City ||--o{ Flight : "dest"
    Flight ||--o{ FlightInstance : "has"
    FlightInstance ||--o{ BookingSegment : "part of"
    Booking ||--|{ BookingSegment : "has"
    Booking ||--|| Payment : "has"

    User {
        uuid id PK
        string username
        string email
        string encrypted_password
    }

    City {
        uuid id PK
        string code UK
        string name
        string timezone
    }

    Flight {
        uuid id PK
        string flight_number
        string origin_city_code FK
        string dest_city_code FK
        time scheduled_departure_time
        time scheduled_arrival_time
        int duration_minutes
        int total_seats
        decimal cost_per_seat
    }

    FlightInstance {
        uuid id PK
        uuid flight_id FK
        date flight_date
        timestamptz departure_time
        timestamptz arrival_time
        int seats_available
        int seats_total
        decimal base_price_per_seat
        string status
    }

    Booking {
        uuid id PK
        uuid user_id FK
        string booking_reference UK
        enum status
        decimal total_amount
        int num_seats
        timestamptz expires_at
    }

    BookingSegment {
        uuid id PK
        uuid booking_id FK
        uuid flight_instance_id FK
        int segment_order
        int num_seats
        decimal price_per_seat
        decimal subtotal
    }

    Payment {
        uuid id PK
        uuid booking_id FK
        decimal amount
        string payment_method
        string payment_reference
        enum status
        string transaction_id
    }
```

---

## 8. UML class diagram (domain entities)

```mermaid
classDiagram
    class User {
        +UUID id
        +str username
        +str email
        +str encrypted_password
        +str full_name
        +str phone
    }

    class City {
        +UUID id
        +str code
        +str name
        +str timezone
    }

    class Flight {
        +UUID id
        +str flight_number
        +str origin_city_code
        +str dest_city_code
        +Time scheduled_departure_time
        +Time scheduled_arrival_time
        +int duration_minutes
        +int total_seats
        +Decimal cost_per_seat
    }

    class FlightInstance {
        +UUID id
        +UUID flight_id
        +Date flight_date
        +DateTime departure_time
        +DateTime arrival_time
        +int seats_available
        +int seats_total
        +Decimal base_price_per_seat
        +str status
    }

    class Booking {
        +UUID id
        +UUID user_id
        +str booking_reference
        +BookingStatus status
        +Decimal total_amount
        +int num_seats
        +DateTime expires_at
    }

    class BookingSegment {
        +UUID id
        +UUID booking_id
        +UUID flight_instance_id
        +int segment_order
        +int num_seats
        +Decimal price_per_seat
        +Decimal subtotal
    }

    class Payment {
        +UUID id
        +UUID booking_id
        +Decimal amount
        +str payment_method
        +str payment_reference
        +PaymentStatus status
        +str transaction_id
    }

    User "1" --> "*" Booking : has
    Flight "1" --> "*" FlightInstance : has
    City "1" --> "*" Flight : origin
    City "1" --> "*" Flight : dest
    Booking "1" --> "*" BookingSegment : has
    Booking "1" --> "1" Payment : has
    FlightInstance "1" --> "*" BookingSegment : part of
```

---

## 9. Sequence: Create booking

```mermaid
sequenceDiagram
    participant C as Client
    participant API as BookingController
    participant Svc as BookingService
    participant FRepo as FlightRepository
    participant BRepo as BookingRepository
    participant PRepo as PaymentRepository
    participant DB as PostgreSQL
    participant Redis as Redis

    C->>+API: POST /bookings (route_id, num_seats, passengers, payment_method)
    API->>+Svc: create_booking(user_id, route_data, ...)

    loop For each segment
        Svc->>+FRepo: lock_flight_instance(instance_id)
        FRepo->>DB: SELECT ... FOR UPDATE
        DB-->>FRepo: FlightInstance
        FRepo-->>-Svc: instance
        Svc->>Svc: Validate ACTIVE, seats_available, not past
    end

    Svc->>BRepo: create_booking(...)
    BRepo->>DB: INSERT Booking, BookingSegments
    Svc->>FRepo: decrement_inventory(instance_id, num_seats)
    FRepo->>DB: UPDATE seats_available
    Svc->>PRepo: create_payment(booking_id, ...)
    PRepo->>DB: INSERT Payment
    Svc->>DB: COMMIT

    Svc->>Redis: add_booking_to_window(booking_id, expires_at)
    Svc-->>-API: booking + payment
    API-->>-C: 200 + booking response
```

---

## 10. Sequence: Flight search (cache hit vs miss)

```mermaid
sequenceDiagram
    participant C as Client
    participant API as FlightController
    participant Svc as FlightSearchService
    participant Cache as RedisRouteCache
    participant FRepo as FlightRepository
    participant Redis as Redis
    participant DB as PostgreSQL

    C->>+API: GET /flights/search?origin=DEL&destination=BOM&date=...
    API->>+Svc: search_flights(...)
    Svc->>+Cache: get_route_search(origin, dest, date, num_seats, max_hops, sort_by)

    alt Cache hit
        Cache->>Redis: GET key (versioned)
        Redis-->>Cache: JSON routes
        Cache->>Redis: ZINCRBY access score
        Cache-->>-Svc: routes
        Svc-->>-API: routes + meta
        API-->>-C: 200 + routes
    else Cache miss
        Cache->>Redis: GET key
        Redis-->>Cache: null
        Cache-->>-Svc: None
        Svc->>+FRepo: search_routes(...)
        FRepo->>DB: Query direct + multi-hop
        DB-->>FRepo: routes
        FRepo-->>-Svc: routes
        Svc->>Cache: set_route_search(...)
        Cache->>Redis: SETEX key, TTL, JSON
        Svc-->>-API: routes + meta
        API-->>-C: 200 + routes
    end
```

---

## 11. Sequence: Expiry processor (every 10s)

```mermaid
sequenceDiagram
    participant Worker as Expiry-Processor
    participant Redis as RedisExpiryWindows
    participant BRepo as BookingRepository
    participant FRepo as FlightRepository
    participant DB as PostgreSQL

    loop Every 10 seconds
        Worker->>+Redis: get_expired_window_id_range()
        Redis-->>-Worker: (latest, oldest)

        loop For window_id from latest to oldest
            Worker->>+Redis: fetch_and_clear_window(window_id)
            Redis->>Redis: LRANGE key; DEL key
            Redis-->>-Worker: [booking_id, ...]

            loop For each booking_id
                Worker->>+BRepo: get_booking_by_id(booking_id)
                BRepo->>DB: SELECT Booking + segments
                DB-->>BRepo: Booking
                BRepo-->>-Worker: booking

                alt PENDING and expires_at < now
                    loop For each distinct flight_instance_id
                        Worker->>+FRepo: lock_and_recalculate_seats(instance_id)
                        FRepo->>DB: SELECT ... FOR UPDATE
                        FRepo->>DB: SUM(segments) WHERE status=CONFIRMED
                        FRepo->>DB: UPDATE seats_available; COMMIT
                        FRepo-->>-Worker: ok
                    end
                    Worker->>BRepo: update_booking_status(booking_id, FAILED)
                    BRepo->>DB: UPDATE bookings SET status=FAILED
                end
            end
        end
    end
```

---

## 12. Sequence: Payment webhook (FAILED)

```mermaid
sequenceDiagram
    participant PSP as PSP
    participant API as App / PaymentChecker
    participant Svc as PaymentService
    participant PRepo as PaymentRepository
    participant BRepo as BookingRepository
    participant Redis as RedisExpiryWindows
    participant DB as PostgreSQL

    PSP->>+API: Webhook (payment_reference, status=FAILED)
    API->>+Svc: process_payment_webhook(ref, FAILED)
    Svc->>PRepo: get_payment_by_reference(ref)
    PRepo->>DB: SELECT
    DB-->>PRepo: Payment
    PRepo-->>Svc: payment
    Svc->>PRepo: update_payment_status(FAILED)
    PRepo->>DB: UPDATE payments
    Svc->>BRepo: update_booking_status(booking_id, FAILED)
    BRepo->>DB: UPDATE bookings
    Svc->>Redis: add_booking_to_failed_window(booking_id)
    Redis->>Redis: RPUSH expiry_window:...
    Svc-->>-API: true
    API-->>-PSP: 200
```

---

## 13. State diagram: Booking status

```mermaid
stateDiagram-v2
    [*] --> PENDING : create_booking
    PENDING --> CONFIRMED : payment CONFIRMED
    PENDING --> FAILED : payment FAILED or expires
    CONFIRMED --> [*]
    FAILED --> [*]
    note right of PENDING : expires_at = now + 15 min
```

---

## 14. State diagram: Payment status

```mermaid
stateDiagram-v2
    [*] --> PENDING : create_payment
    PENDING --> CONFIRMED : webhook/verify SUCCESS
    PENDING --> FAILED : webhook/verify FAILED
    CONFIRMED --> [*]
    FAILED --> [*]
```

---

## 15. Redis structures (conceptual)

```mermaid
flowchart TB
    subgraph RouteCache["Route cache"]
        V[route_search:version]
        K["route_search:v{N}:{origin}:{dest}:{date}:..."]
        P[route_search:published SET]
        A[route_search:access ZSET]
        I[route_search:refresh:invalidated SET]
        V --> K
        K --> P
        K --> A
        I
    end

    subgraph ExpiryWindows["Expiry windows"]
        W["expiry_window:{window_id}"]
        W --> L["LIST of booking_id"]
    end
```

---

## 16. Layer / dependency flow (clean architecture)

```mermaid
flowchart TB
    subgraph API["API Layer"]
        Routes[routes]
        Deps[dependencies]
    end

    subgraph Application["Application Layer"]
        Controllers[Controllers]
    end

    subgraph Domain["Domain / Services"]
        Services[Services]
    end

    subgraph Data["Data Layer"]
        Repos[Repositories]
        Models[Models]
    end

    subgraph External["External"]
        DB[(PostgreSQL)]
        Redis[(Redis)]
    end

    Routes --> Deps
    Deps --> Controllers
    Controllers --> Services
    Services --> Repos
    Repos --> Models
    Repos --> DB
    Services --> Redis
```

---

*Diagrams use Mermaid. Render in GitHub, VS Code (Mermaid extension), or https://mermaid.live.*
