"""Create initial schema from SQLAlchemy models.

Revision ID: 0001_create_schema
Revises:
Create Date: 2026-02-13
"""

from alembic import op
import sqlalchemy as sa
import sqlalchemy.dialects.postgresql as psql

# revision identifiers, used by Alembic.
revision = "0001_create_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    # PostgreSQL extension (required for UUID generation)
    conn.execute(sa.text('CREATE EXTENSION IF NOT EXISTS "uuid-ossp";'))

    op.create_table(
        "cities",
        sa.Column("id", sa.UUID(), nullable=False, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("code", sa.String(length=3), unique=True, nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("timezone", sa.String(length=50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_cities_name"),
    )
    op.create_index("idx_city_name", "cities", ["name"], unique=False)

    op.create_table(
        "users",
        sa.Column("id", sa.UUID(), nullable=False, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("username", sa.String(length=50), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("encrypted_password", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=100), nullable=True),
        sa.Column("phone", sa.String(length=20), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("username", name="uq_users_username"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("idx_user_username", "users", ["username"], unique=False)
    op.create_index("idx_user_email", "users", ["email"], unique=False)

    op.create_table(
        "flights",
        sa.Column("id", sa.UUID(), nullable=False, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("flight_number", sa.String(length=10), nullable=False),
        sa.Column("origin_city_code", sa.String(length=3), nullable=False),
        sa.Column("dest_city_code", sa.String(length=3), nullable=False),
        sa.Column("scheduled_departure_time", sa.Time(), nullable=False),
        sa.Column("scheduled_arrival_time", sa.Time(), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("total_seats", sa.Integer(), nullable=False),
        sa.Column("cost_per_seat", sa.Numeric(10, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["origin_city_code"], ["cities.code"], name="flights_origin_city_code_fkey"),
        sa.ForeignKeyConstraint(["dest_city_code"], ["cities.code"], name="flights_dest_city_code_fkey"),
    )
    op.create_index("idx_flight_number", "flights", ["flight_number"], unique=False)

    op.create_table(
        "flight_instances",
        sa.Column("id", sa.UUID(), nullable=False, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("flight_id", sa.UUID(), nullable=False),
        sa.Column("flight_date", sa.Date(), nullable=False),
        sa.Column("departure_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("arrival_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("seats_available", sa.Integer(), nullable=False),
        sa.Column("seats_total", sa.Integer(), nullable=False),
        sa.Column("base_price_per_seat", sa.Numeric(10, 2), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default=sa.text("'ACTIVE'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["flight_id"], ["flights.id"], name="flight_instances_flight_id_fkey"),
    )
    op.create_index("idx_flight_instance_date", "flight_instances", ["flight_date"], unique=False)
    op.create_index("idx_flight_instance_time", "flight_instances", ["departure_time", "arrival_time"], unique=False)
    op.create_index("idx_flight_instance_active", "flight_instances", ["status"], unique=False)
    op.create_index("idx_flight_instance_seats", "flight_instances", ["seats_available"], unique=False)

    op.create_table(
        "bookings",
        sa.Column("id", sa.UUID(), nullable=False, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("booking_reference", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default=sa.text("'PENDING'")),
        sa.Column("total_amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("booking_details", psql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("num_seats", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="bookings_user_id_fkey"),
        sa.UniqueConstraint("booking_reference", name="uq_bookings_booking_reference"),
    )
    op.create_index("idx_booking_user", "bookings", ["user_id", "created_at"], unique=False)
    op.create_index("idx_booking_reference", "bookings", ["booking_reference"], unique=False)
    op.create_index("idx_booking_status", "bookings", ["status"], unique=False)

    op.create_table(
        "booking_segments",
        sa.Column("id", sa.UUID(), nullable=False, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("booking_id", sa.UUID(), nullable=False),
        sa.Column("flight_instance_id", sa.UUID(), nullable=False),
        sa.Column("segment_order", sa.Integer(), nullable=False),
        sa.Column("num_seats", sa.Integer(), nullable=False),
        sa.Column("price_per_seat", sa.Numeric(10, 2), nullable=False),
        sa.Column("subtotal", sa.Numeric(10, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"], name="booking_segments_booking_id_fkey"),
        sa.ForeignKeyConstraint(["flight_instance_id"], ["flight_instances.id"], name="booking_segments_flight_instance_id_fkey"),
    )
    op.create_index("idx_booking_segment_booking", "booking_segments", ["booking_id", "segment_order"], unique=False)
    op.create_index("idx_booking_segment_flight", "booking_segments", ["flight_instance_id"], unique=False)

    op.create_table(
        "payments",
        sa.Column("id", sa.UUID(), nullable=False, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("booking_id", sa.UUID(), nullable=False),
        sa.Column("amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("payment_method", sa.String(length=50), nullable=False),
        sa.Column("payment_reference", sa.String(length=100), nullable=True),
        sa.Column("payment_details", psql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("status", sa.String(length=20), nullable=False, server_default=sa.text("'PENDING'")),
        sa.Column("transaction_id", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"], name="payments_booking_id_fkey"),
        sa.UniqueConstraint("booking_id", name="uq_payments_booking_id"),
    )
    op.create_index("idx_payment_booking", "payments", ["booking_id"], unique=False)
    op.create_index("idx_payment_status", "payments", ["status"], unique=False)
    op.create_index("idx_payment_reference", "payments", ["payment_reference"], unique=False)


def downgrade() -> None:
    conn = op.get_bind()

    # Drop triggers (if they exist)
    for table in ("payments", "booking_segments", "bookings", "flight_instances", "flights", "users", "cities"):
        conn.execute(sa.text(f"DROP TRIGGER IF EXISTS update_{table}_updated_at ON {table};"))

    conn.execute(sa.text("DROP FUNCTION IF EXISTS update_updated_at_column();"))

    # Drop tables in reverse dependency order
    op.drop_table("payments")
    op.drop_table("booking_segments")
    op.drop_table("bookings")
    op.drop_table("flight_instances")
    op.drop_table("flights")
    op.drop_table("users")
    op.drop_table("cities")
