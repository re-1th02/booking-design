"""Unit tests for BookingReconciler and _get_expiry_windows."""
import uuid
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock, patch
import pytest
from primitives.status import BookingStatus
from services.booking_reconciler import BookingReconciler, _get_expiry_windows


@pytest.fixture
def mock_db():
    return MagicMock()


@pytest.fixture
def mock_expiry_windows():
    w = MagicMock()
    w.is_available.return_value = True
    w.get_expired_window_id_range.return_value = (100, 98)
    w.fetch_and_clear_window.side_effect = [
        [str(uuid.uuid4())],
        [],
        [],
    ]
    return w


class TestGetExpiryWindows:
    def test_get_expiry_windows_returns_none_when_import_fails(self):
        with patch("cache.redis_expiry_windows.RedisExpiryWindows", side_effect=Exception("no redis")):
            with patch("config.settings", MagicMock(REDIS_URL="redis://localhost")):
                result = _get_expiry_windows()
        assert result is None

    def test_get_expiry_windows_returns_instance_when_available(self):
        mock_instance = MagicMock()
        with patch("cache.redis_expiry_windows.RedisExpiryWindows", return_value=mock_instance):
            with patch("config.settings", MagicMock(REDIS_URL="redis://localhost")):
                result = _get_expiry_windows()
        assert result is mock_instance


class TestBookingReconcilerRunOnce:
    def test_run_once_returns_zeros_when_expiry_windows_unavailable(self, mock_db):
        reconciler = BookingReconciler(mock_db, expiry_windows=None)
        with patch.object(reconciler, "expiry_windows", None):
            result = reconciler.run_once()
        assert result == {"processed": 0, "skipped": 0, "errors": 0, "windows_processed": 0}

    def test_run_once_returns_zeros_when_is_available_false(self, mock_db):
        mock_win = MagicMock()
        mock_win.is_available.return_value = False
        reconciler = BookingReconciler(mock_db, expiry_windows=mock_win)
        result = reconciler.run_once()
        assert result == {"processed": 0, "skipped": 0, "errors": 0, "windows_processed": 0}
        mock_win.get_expired_window_id_range.assert_not_called()

    def test_run_once_processes_fetched_windows(self, mock_db, mock_expiry_windows):
        booking_id = uuid.uuid4()
        mock_expiry_windows.get_expired_window_id_range.return_value = (10, 10)
        mock_expiry_windows.fetch_and_clear_window.side_effect = [[str(booking_id)]]

        mock_booking = MagicMock()
        mock_booking.status = MagicMock(value=BookingStatus.PENDING.value)
        mock_booking.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        mock_booking.segments = [MagicMock(flight_instance_id=uuid.uuid4())]

        mock_booking_repo = MagicMock()
        mock_booking_repo.get_booking_by_id.return_value = mock_booking
        mock_flight_repo = MagicMock()

        with (
            patch("services.booking_reconciler.BookingRepository", return_value=mock_booking_repo),
            patch("services.booking_reconciler.FlightRepository", return_value=mock_flight_repo),
        ):
            reconciler = BookingReconciler(mock_db, expiry_windows=mock_expiry_windows)
            result = reconciler.run_once()

        assert result["windows_processed"] == 1
        assert result["processed"] == 1
        mock_booking_repo.update_booking_status.assert_called_once_with(booking_id, BookingStatus.FAILED)
        mock_flight_repo.lock_and_recalculate_seats.assert_called()

    def test_run_once_skips_non_pending_booking(self, mock_db, mock_expiry_windows):
        booking_id = uuid.uuid4()
        mock_expiry_windows.get_expired_window_id_range.return_value = (10, 10)
        mock_expiry_windows.fetch_and_clear_window.side_effect = [[str(booking_id)]]

        mock_booking = MagicMock()
        mock_booking.status = MagicMock(value=BookingStatus.CONFIRMED.value)

        mock_booking_repo = MagicMock()
        mock_booking_repo.get_booking_by_id.return_value = mock_booking

        with patch("services.booking_reconciler.BookingRepository", return_value=mock_booking_repo):
            reconciler = BookingReconciler(mock_db, expiry_windows=mock_expiry_windows)
            result = reconciler.run_once()

        assert result["processed"] == 0
        assert result["skipped"] == 1
        mock_booking_repo.update_booking_status.assert_not_called()

    def test_run_once_skips_booking_not_found(self, mock_db, mock_expiry_windows):
        booking_id = uuid.uuid4()
        mock_expiry_windows.get_expired_window_id_range.return_value = (10, 10)
        mock_expiry_windows.fetch_and_clear_window.side_effect = [[str(booking_id)]]

        mock_booking_repo = MagicMock()
        mock_booking_repo.get_booking_by_id.return_value = None

        with patch("services.booking_reconciler.BookingRepository", return_value=mock_booking_repo):
            reconciler = BookingReconciler(mock_db, expiry_windows=mock_expiry_windows)
            result = reconciler.run_once()

        assert result["processed"] == 0
        assert result["skipped"] == 1

    def test_process_booking_ids_increments_errors_for_invalid_uuid(self, mock_db):
        mock_booking_repo = MagicMock()
        mock_flight_repo = MagicMock()
        with (
            patch("services.booking_reconciler.BookingRepository", return_value=mock_booking_repo),
            patch("services.booking_reconciler.FlightRepository", return_value=mock_flight_repo),
        ):
            reconciler = BookingReconciler(mock_db, expiry_windows=MagicMock())
            result = {"processed": 0, "skipped": 0, "errors": 0}
            reconciler._process_booking_ids(["not-a-uuid"], window_id=1, now=datetime.now(timezone.utc), result=result)
        assert result["errors"] == 1

    def test_process_booking_ids_handles_failed_prefix(self, mock_db):
        """Bookings in failed window (prefix 'failed:') are processed even if not PENDING."""
        booking_id = uuid.uuid4()
        mock_booking = MagicMock()
        mock_booking.status = MagicMock(value=BookingStatus.PENDING.value)
        mock_booking.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        mock_booking.segments = [MagicMock(flight_instance_id=uuid.uuid4())]

        mock_booking_repo = MagicMock()
        mock_booking_repo.get_booking_by_id.return_value = mock_booking
        mock_flight_repo = MagicMock()

        with (
            patch("services.booking_reconciler.BookingRepository", return_value=mock_booking_repo),
            patch("services.booking_reconciler.FlightRepository", return_value=mock_flight_repo),
        ):
            reconciler = BookingReconciler(mock_db, expiry_windows=MagicMock())
            result = {"processed": 0, "skipped": 0, "errors": 0}
            reconciler._process_booking_ids([f"failed:{booking_id}"], window_id=1, now=datetime.now(timezone.utc), result=result)
        assert result["processed"] == 1
        mock_booking_repo.update_booking_status.assert_called_once_with(booking_id, BookingStatus.FAILED)
