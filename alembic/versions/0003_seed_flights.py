"""Seed many flights and flight instances (dev/test).

Revision ID: 0003_seed_flights
Revises: 0002_seed_sample_data
Create Date: 2026-02-14
"""

from alembic import op
import sqlalchemy as sa
from datetime import date, timedelta

revision = "0003_seed_flights"
down_revision = "0002_seed_sample_data"
branch_labels = None
depends_on = None

# Routes (origin, dest) to create flights for
ROUTES = [
    ("DEL", "BOM"),
    ("DEL", "BLR"),
    ("DEL", "MAA"),
    ("DEL", "CCU"),
    ("BOM", "DEL"),
    ("BOM", "BLR"),
    ("BOM", "GOI"),
    ("BLR", "DEL"),
    ("BLR", "BOM"),
    ("BLR", "MAA"),
    ("BLR", "HYD"),
    ("MAA", "DEL"),
    ("MAA", "BLR"),
    ("MAA", "COK"),
    ("CCU", "DEL"),
    ("CCU", "BLR"),
    ("HYD", "BLR"),
    ("HYD", "DEL"),
    ("PNQ", "DEL"),
    ("PNQ", "BOM"),
    ("AMD", "DEL"),
    ("AMD", "BOM"),
    ("GOI", "BOM"),
    ("GOI", "BLR"),
    ("COK", "MAA"),
    ("COK", "BLR"),
]

# Flight number prefix and range per route (e.g. 6E101-6E105 for DEL-BOM)
FLIGHTS_PER_ROUTE = 4
DAYS_AHEAD = 21
SEATS_TOTAL = 180
BASE_PRICES = (3500, 4200, 5100, 6000, 7500)  # vary by flight


def upgrade() -> None:
    conn = op.get_bind()
    flight_number_seq = 100
    today = date.today()

    for origin_code, dest_code in ROUTES:
        # Departure/arrival times (varied)
        for f in range(FLIGHTS_PER_ROUTE):
            flight_number = f"6E{flight_number_seq}"
            flight_number_seq += 1
            dep_h, dep_m = 6 + (f * 3), 0
            dur_min = 60 + (f * 25)
            arr_h = dep_h + (dur_min // 60)
            arr_m = dep_m + (dur_min % 60)
            if arr_m >= 60:
                arr_h += 1
                arr_m -= 60
            cost = BASE_PRICES[f % len(BASE_PRICES)]

            r = conn.execute(
                sa.text("""
                    INSERT INTO flights (
                        flight_number, origin_city_code, dest_city_code,
                        scheduled_departure_time, scheduled_arrival_time,
                        duration_minutes, total_seats, cost_per_seat
                    ) VALUES (
                        :fn, :origin_code, :dest_code,
                        CAST(:dep AS time), CAST(:arr AS time),
                        :dur, :seats, :cost
                    )
                    RETURNING id
                """),
                {
                    "fn": flight_number,
                    "origin_code": origin_code,
                    "dest_code": dest_code,
                    "dep": f"{dep_h:02d}:{dep_m:02d}:00",
                    "arr": f"{arr_h:02d}:{arr_m:02d}:00",
                    "dur": dur_min,
                    "seats": SEATS_TOTAL,
                    "cost": cost,
                },
            )
            row = r.fetchone()
            if not row:
                continue
            flight_id = row[0]

            # Insert flight instances for the next DAYS_AHEAD days
            for d in range(DAYS_AHEAD):
                flight_date = today + timedelta(days=d)
                dep_ts = f"{flight_date.isoformat()}T{dep_h:02d}:{dep_m:02d}:00+05:30"
                arr_ts = f"{flight_date.isoformat()}T{arr_h:02d}:{arr_m:02d}:00+05:30"
                seats_avail = SEATS_TOTAL - (d % 30)
                if seats_avail < 10:
                    seats_avail = 50

                conn.execute(
                    sa.text("""
                        INSERT INTO flight_instances (
                            flight_id, flight_date, departure_time, arrival_time,
                            seats_available, seats_total, base_price_per_seat, status
                        ) VALUES (
                            :fid, CAST(:fdate AS date),
                            CAST(:dep AS timestamptz), CAST(:arr AS timestamptz),
                            :savail, :stot, :price, 'ACTIVE'
                        )
                    """),
                    {
                        "fid": flight_id,
                        "fdate": flight_date.isoformat(),
                        "dep": dep_ts,
                        "arr": arr_ts,
                        "savail": seats_avail,
                        "stot": SEATS_TOTAL,
                        "price": cost,
                    },
                )


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("DELETE FROM payments"))
    conn.execute(sa.text("DELETE FROM booking_segments"))
    conn.execute(sa.text("DELETE FROM bookings"))
    conn.execute(sa.text("DELETE FROM flight_instances"))
    conn.execute(sa.text("DELETE FROM flights"))
