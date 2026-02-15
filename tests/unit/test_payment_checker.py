"""Unit tests for PaymentChecker."""
import asyncio
import uuid
from unittest.mock import MagicMock, AsyncMock, patch
import pytest
from models.payment import Payment
from services.payment_checker import PaymentChecker


def _run(coro):
    """Run async coroutine from sync test."""
    return asyncio.run(coro)


@pytest.fixture
def mock_db():
    return MagicMock()


@pytest.fixture
def mock_psp_client():
    client = MagicMock()
    client.fetch_status = AsyncMock(return_value=MagicMock(status="CONFIRMED", transaction_id="TXN1"))
    return client


@pytest.fixture
def mock_payment():
    p = MagicMock(spec=Payment)
    p.id = uuid.uuid4()
    p.payment_reference = "psp-ref-123"
    p.status = MagicMock(value="PENDING")
    return p


class TestPaymentCheckerInit:
    def test_init_uses_provided_psp_client(self, mock_db, mock_psp_client):
        with (
            patch("services.payment_checker.PaymentRepository"),
            patch("services.payment_checker.PaymentService"),
        ):
            checker = PaymentChecker(mock_db, psp_client=mock_psp_client)
        assert checker.psp_client is mock_psp_client

    def test_init_creates_default_psp_client_when_none_provided(self, mock_db):
        with (
            patch("services.payment_checker.PaymentRepository"),
            patch("services.payment_checker.PaymentService"),
            patch("services.payment_checker.PSPClient") as mock_psp_cls,
        ):
            checker = PaymentChecker(mock_db)
        mock_psp_cls.assert_called_once()
        assert checker.psp_client is not None


class TestPaymentCheckerCheckPendingPayments:
    def test_check_pending_payments_empty_list_returns_zeros(self, mock_db, mock_psp_client):
        with (
            patch("services.payment_checker.PaymentRepository") as mock_repo_cls,
            patch("services.payment_checker.PaymentService") as mock_svc_cls,
        ):
            mock_repo_cls.return_value.get_pending_payments.return_value = []
            checker = PaymentChecker(mock_db, psp_client=mock_psp_client)
            result = _run(checker.check_pending_payments([]))
        assert result == {"checked": 0, "updated": 0, "skipped": 0, "errors": 0}

    def test_check_pending_payments_skips_without_reference(self, mock_db, mock_psp_client):
        p = MagicMock()
        p.id = uuid.uuid4()
        p.payment_reference = None
        with (
            patch("services.payment_checker.PaymentRepository"),
            patch("services.payment_checker.PaymentService") as mock_svc_cls,
        ):
            checker = PaymentChecker(mock_db, psp_client=mock_psp_client)
            result = _run(checker.check_pending_payments([p]))
        assert result["checked"] == 0
        assert result["skipped"] == 1
        mock_psp_client.fetch_status.assert_not_called()

    def test_check_pending_payments_fetches_and_updates_via_webhook(
        self, mock_db, mock_psp_client, mock_payment
    ):
        mock_payment_repo = MagicMock()
        mock_payment_service = MagicMock()
        mock_payment_service.process_payment_webhook.return_value = True

        with (
            patch("services.payment_checker.PaymentRepository", return_value=mock_payment_repo),
            patch("services.payment_checker.PaymentService", return_value=mock_payment_service),
        ):
            checker = PaymentChecker(mock_db, psp_client=mock_psp_client)
            mock_psp_client.fetch_status.return_value = MagicMock(
                status="CONFIRMED", transaction_id="TXN1"
            )
            result = _run(checker.check_pending_payments([mock_payment]))

        assert result["checked"] == 1
        assert result["updated"] == 1
        assert result["skipped"] == 0
        mock_psp_client.fetch_status.assert_called_once_with("psp-ref-123")
        mock_payment_service.process_payment_webhook.assert_called_once_with(
            payment_reference="psp-ref-123",
            status="CONFIRMED",
            transaction_id="TXN1",
        )

    def test_check_pending_payments_does_not_count_pending_status_as_updated(
        self, mock_db, mock_psp_client, mock_payment
    ):
        mock_payment_service = MagicMock()
        mock_psp_client.fetch_status.return_value = MagicMock(status="PENDING", transaction_id=None)

        with (
            patch("services.payment_checker.PaymentRepository"),
            patch("services.payment_checker.PaymentService", return_value=mock_payment_service),
        ):
            checker = PaymentChecker(mock_db, psp_client=mock_psp_client)
            result = _run(checker.check_pending_payments([mock_payment]))

        assert result["checked"] == 1
        assert result["updated"] == 0
        # Service skips webhook when PSP status is PENDING (continue), so webhook is not called
        mock_payment_service.process_payment_webhook.assert_not_called()


class TestPaymentCheckerCheckAllPendingPayments:
    def test_check_all_pending_payments_aggregates_batches(self, mock_db, mock_psp_client):
        mock_payment_repo = MagicMock()
        mock_payment_repo.get_pending_payments.return_value = []
        mock_payment_service = MagicMock()

        with (
            patch("services.payment_checker.PaymentRepository", return_value=mock_payment_repo),
            patch("services.payment_checker.PaymentService", return_value=mock_payment_service),
        ):
            checker = PaymentChecker(mock_db, psp_client=mock_psp_client)
            result = _run(checker.check_all_pending_payments(batch_size=100))

        assert result["checked"] == 0
        assert result["updated"] == 0
        assert result["skipped"] == 0
        assert result["errors"] == 0
        assert "batches" in result


class TestPaymentCheckerVerifyPaymentStatus:
    def test_verify_payment_status_by_reference_success(
        self, mock_db, mock_psp_client, mock_payment
    ):
        mock_payment_repo = MagicMock()
        mock_payment_repo.get_payment_by_reference.return_value = mock_payment
        mock_payment_repo.get_payment_by_id.return_value = None
        mock_payment_service = MagicMock()
        mock_payment_service.process_payment_webhook.return_value = True
        mock_psp_client.fetch_status.return_value = MagicMock(
            status="CONFIRMED", transaction_id="TXN1"
        )

        with (
            patch("services.payment_checker.PaymentRepository", return_value=mock_payment_repo),
            patch("services.payment_checker.PaymentService", return_value=mock_payment_service),
        ):
            checker = PaymentChecker(mock_db, psp_client=mock_psp_client)
            result = _run(checker.verify_payment_status(payment_reference="psp-ref-123"))

        assert result["success"] is True
        assert result["payment_id"] == str(mock_payment.id)
        assert result["payment_reference"] == "psp-ref-123"
        assert result["new_status"] == "CONFIRMED"
        assert result["updated"] is True

    def test_verify_payment_status_payment_not_found(self, mock_db, mock_psp_client):
        mock_payment_repo = MagicMock()
        mock_payment_repo.get_payment_by_reference.return_value = None

        with (
            patch("services.payment_checker.PaymentRepository", return_value=mock_payment_repo),
            patch("services.payment_checker.PaymentService"),
        ):
            checker = PaymentChecker(mock_db, psp_client=mock_psp_client)
            result = _run(checker.verify_payment_status(payment_reference="nonexistent"))

        assert result["success"] is False
        assert result["error"] == "payment not found"

    def test_verify_payment_status_no_reference_on_payment_returns_error(
        self, mock_db, mock_psp_client, mock_payment
    ):
        mock_payment.payment_reference = None
        mock_payment_repo = MagicMock()
        mock_payment_repo.get_payment_by_id.return_value = mock_payment

        with (
            patch("services.payment_checker.PaymentRepository", return_value=mock_payment_repo),
            patch("services.payment_checker.PaymentService"),
        ):
            checker = PaymentChecker(mock_db, psp_client=mock_psp_client)
            result = _run(checker.verify_payment_status(payment_id=str(mock_payment.id)))

        assert result["success"] is False
        assert "payment_reference" in result["error"]

    def test_verify_payment_status_invalid_payment_id_uuid(self, mock_db, mock_psp_client):
        with (
            patch("services.payment_checker.PaymentRepository"),
            patch("services.payment_checker.PaymentService"),
        ):
            checker = PaymentChecker(mock_db, psp_client=mock_psp_client)
            result = _run(checker.verify_payment_status(payment_id="not-a-uuid"))

        assert result["success"] is False
        assert result["error"] == "invalid payment_id"
