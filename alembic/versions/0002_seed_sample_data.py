"""Seed sample data (dev/test).

Revision ID: 0002_seed_sample_data
Revises: 0001_create_schema
Create Date: 2026-02-13
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "0002_seed_sample_data"
down_revision = "0001_create_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    conn.execute(
        sa.text(
            """
            INSERT INTO cities (code, name, timezone) VALUES
            ('DEL', 'Delhi', 'Asia/Kolkata'),
            ('BOM', 'Mumbai', 'Asia/Kolkata'),
            ('BLR', 'Bangalore', 'Asia/Kolkata'),
            ('CCU', 'Kolkata', 'Asia/Kolkata'),
            ('MAA', 'Chennai', 'Asia/Kolkata'),
            ('HYD', 'Hyderabad', 'Asia/Kolkata'),
            ('PNQ', 'Pune', 'Asia/Kolkata'),
            ('GOI', 'Goa', 'Asia/Kolkata'),
            ('COK', 'Kochi', 'Asia/Kolkata'),
            ('AMD', 'Ahmedabad', 'Asia/Kolkata')
            ON CONFLICT (code) DO NOTHING;
            """
        )
    )

    conn.execute(
        sa.text(
            """
            INSERT INTO users (username, email, encrypted_password, full_name, phone) VALUES
            ('testuser', 'test@example.com', '$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LewY5GyYq5x5Z5Z5O', 'Test User', '1234567890')
            ON CONFLICT (username) DO NOTHING;
            """
        )
    )


def downgrade() -> None:
    conn = op.get_bind()

    conn.execute(sa.text("DELETE FROM users WHERE username = 'testuser';"))
    conn.execute(
        sa.text(
            """
            DELETE FROM cities
            WHERE code IN ('DEL','BOM','BLR','CCU','MAA','HYD','PNQ','GOI','COK','AMD');
            """
        )
    )
