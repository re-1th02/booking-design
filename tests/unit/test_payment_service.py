"""Unit tests for PaymentService with mocked repositories."""
import uuid
from unittest.mock import MagicMock, patch
import pytest
from services.payment_service import PaymentService
from primitives.status import PaymentStatus, BookingStatus


@pytest.fixture
def mock_db():
    return MagicMock()


@pytest.fixture
def mock_payment():
    p = MagicMock()
    p.id = uuid.uuid4()
    p.booking_id = uuid.uuid4()
    p.payment_reference = "psp-ref-456"
    p.status = PaymentStatus.PENDING
    return p


class TestPaymentServiceProcessWebhook:
    def test_process_webhook_returns_false_when_payment_not_found(self, mock_db):
        mock_payment_repo = MagicMock()
        mock_payment_repo.get_payment_by_reference.return_value = None

        with patch("services.payment_service.PaymentRepository", return_value=mock_payment_repo):
            service = PaymentService(mock_db)
            result = service.process_payment_webhook(
                payment_reference="nonexistent",
                status="CONFIRMED",
            )
        assert result is False
        mock_payment_repo.get_payment_by_reference.assert_called_once_with("nonexistent")
        mock_payment_repo.update_payment_status.assert_not_called()

    def test_process_webhook_confirmed_updates_payment_and_booking(self, mock_db, mock_payment):
        mock_payment_repo = MagicMock()
        mock_payment_repo.get_payment_by_reference.return_value = mock_payment
        mock_payment_repo.update_payment_status.return_value = True

        mock_booking_repo = MagicMock()

        with (
            patch("services.payment_service.PaymentRepository", return_value=mock_payment_repo),
            patch("services.payment_service.BookingRepository", return_value=mock_booking_repo),
        ):
            service = PaymentService(mock_db)
            result = service.process_payment_webhook(
                payment_reference=mock_payment.payment_reference,
                status="CONFIRMED",
                transaction_id="TXN789",
            )
        assert result is True
        mock_payment_repo.update_payment_status.assert_called_once()
        call_kw = mock_payment_repo.update_payment_status.call_args[1]
        assert call_kw["payment_id"] == mock_payment.id
        assert call_kw["status"] == "CONFIRMED"
        assert call_kw["transaction_id"] == "TXN789"
        mock_booking_repo.update_booking_status.assert_called_once_with(
            booking_id=mock_payment.booking_id,
            status=BookingStatus.CONFIRMED,
        )

    def test_process_webhook_success_normalized_to_confirmed(self, mock_db, mock_payment):
        mock_payment_repo = MagicMock()
        mock_payment_repo.get_payment_by_reference.return_value = mock_payment
        mock_payment_repo.update_payment_status.return_value = True
        mock_booking_repo = MagicMock()

        with (
            patch("services.payment_service.PaymentRepository", return_value=mock_payment_repo),
            patch("services.payment_service.BookingRepository", return_value=mock_booking_repo),
        ):
            service = PaymentService(mock_db)
            result = service.process_payment_webhook(
                payment_reference=mock_payment.payment_reference,
                status="SUCCESS",
                transaction_id="TXN-SUCCESS",
            )
        assert result is True
        call_kw = mock_payment_repo.update_payment_status.call_args[1]
        assert call_kw["status"] == "CONFIRMED"
        mock_booking_repo.update_booking_status.assert_called_once_with(
            booking_id=mock_payment.booking_id,
            status=BookingStatus.CONFIRMED,
        )

    def test_process_webhook_failed_updates_payment_and_booking(self, mock_db, mock_payment):
        mock_payment_repo = MagicMock()
        mock_payment_repo.get_payment_by_reference.return_value = mock_payment
        mock_payment_repo.update_payment_status.return_value = True
        mock_booking_repo = MagicMock()

        with (
            patch("services.payment_service.PaymentRepository", return_value=mock_payment_repo),
            patch("services.payment_service.BookingRepository", return_value=mock_booking_repo),
        ):
            service = PaymentService(mock_db)
            result = service.process_payment_webhook(
                payment_reference=mock_payment.payment_reference,
                status="FAILED",
            )
        assert result is True
        call_kw = mock_payment_repo.update_payment_status.call_args[1]
        assert call_kw["status"] == "FAILED"
        mock_booking_repo.update_booking_status.assert_called_once_with(
            booking_id=mock_payment.booking_id,
            status=BookingStatus.FAILED,
        )

    def test_process_webhook_pending_does_not_update_booking(self, mock_db, mock_payment):
        mock_payment_repo = MagicMock()
        mock_payment_repo.get_payment_by_reference.return_value = mock_payment
        mock_payment_repo.update_payment_status.return_value = True
        mock_booking_repo = MagicMock()

        with (
            patch("services.payment_service.PaymentRepository", return_value=mock_payment_repo),
            patch("services.payment_service.BookingRepository", return_value=mock_booking_repo),
        ):
            service = PaymentService(mock_db)
            result = service.process_payment_webhook(
                payment_reference=mock_payment.payment_reference,
                status="PENDING",
            )
        assert result is True
        mock_payment_repo.update_payment_status.assert_called_once()
        mock_booking_repo.update_booking_status.assert_not_called()

    def test_process_webhook_idempotent_second_call_still_succeeds(self, mock_db, mock_payment):
        mock_payment_repo = MagicMock()
        mock_payment_repo.get_payment_by_reference.return_value = mock_payment
        mock_payment_repo.update_payment_status.return_value = True
        mock_booking_repo = MagicMock()

        with (
            patch("services.payment_service.PaymentRepository", return_value=mock_payment_repo),
            patch("services.payment_service.BookingRepository", return_value=mock_booking_repo),
        ):
            service = PaymentService(mock_db)
            first = service.process_payment_webhook(
                payment_reference=mock_payment.payment_reference,
                status="CONFIRMED",
            )
            second = service.process_payment_webhook(
                payment_reference=mock_payment.payment_reference,
                status="CONFIRMED",
            )
        assert first is True
        assert second is True
        assert mock_payment_repo.update_payment_status.call_count == 2
        assert mock_booking_repo.update_booking_status.call_count == 2
