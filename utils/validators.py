"""Validation utilities."""
from datetime import date, datetime
from typing import Optional
import re


def validate_iata_code(code: str) -> bool:
    """Validate IATA airport code (3 letters)."""
    if not code or len(code) != 3:
        return False
    return bool(re.match(r'^[A-Z]{3}$', code.upper()))


def validate_date(date_str: str) -> Optional[date]:
    """Validate and parse date string (YYYY-MM-DD)."""
    try:
        parsed_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        if parsed_date < date.today():
            return None
        return parsed_date
    except ValueError:
        return None


def validate_num_seats(num_seats: int) -> bool:
    """Validate number of seats (1-9)."""
    return 1 <= num_seats <= 9


def generate_booking_reference() -> str:
    """Generate unique booking reference."""
    import random
    import string
    prefix = "IN6E"
    suffix = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
    return f"{prefix}{suffix}"
