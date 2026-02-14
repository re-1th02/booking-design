"""Unit tests for validators."""
from datetime import date, timedelta
import pytest
from utils.validators import validate_iata_code, validate_date, validate_num_seats, generate_booking_reference


class TestValidateIataCode:
    def test_valid_uppercase(self):
        assert validate_iata_code("DEL") is True
        assert validate_iata_code("BOM") is True

    def test_valid_lowercase_normalized(self):
        assert validate_iata_code("del") is True
        assert validate_iata_code("bom") is True

    def test_invalid_length(self):
        assert validate_iata_code("DE") is False
        assert validate_iata_code("DELH") is False

    def test_invalid_non_alpha(self):
        assert validate_iata_code("12") is False
        assert validate_iata_code("D1L") is False

    def test_empty_or_none(self):
        assert validate_iata_code("") is False
        assert validate_iata_code(None) is False


class TestValidateDate:
    def test_valid_future_date(self):
        future = (date.today() + timedelta(days=30)).strftime("%Y-%m-%d")
        assert validate_date(future) == date.today() + timedelta(days=30)

    def test_valid_today(self):
        today = date.today().strftime("%Y-%m-%d")
        assert validate_date(today) == date.today()

    def test_past_date_returns_none(self):
        past = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
        assert validate_date(past) is None

    def test_invalid_format_returns_none(self):
        assert validate_date("13-02-2026") is None
        assert validate_date("2026/02/13") is None
        assert validate_date("not-a-date") is None


class TestValidateNumSeats:
    def test_valid_range(self):
        for n in range(1, 10):
            assert validate_num_seats(n) is True

    def test_invalid_zero(self):
        assert validate_num_seats(0) is False

    def test_invalid_negative(self):
        assert validate_num_seats(-1) is False

    def test_invalid_over_nine(self):
        assert validate_num_seats(10) is False


class TestGenerateBookingReference:
    def test_format(self):
        ref = generate_booking_reference()
        assert ref.startswith("IN6E")
        assert len(ref) == 10
        assert ref[4:].isalnum()

    def test_multiple_differ(self):
        refs = {generate_booking_reference() for _ in range(20)}
        assert len(refs) == 20
