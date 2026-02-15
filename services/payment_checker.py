"""Payment checker: fetch pending payments, sync status from PSP (async, concurrent)."""
import asyncio
import logging
import uuid as uuid_mod
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from gateways.psp_client import PSPClient
from models.payment import Payment
from repositories.payment_repository import PaymentRepository
from services.payment_service import PaymentService

logger = logging.getLogger(__name__)


def _default_psp_client() -> PSPClient:
    """Build PSP client from config, or default stub if not configured."""
    try:
        from config import settings
        return PSPClient(
            base_url=settings.PSP_STATUS_URL,
            api_key=settings.PSP_API_KEY,
        )
    except Exception:
        return PSPClient()


class PaymentChecker:
    """
    Fetches pending payments from DB, queries PSP for status (concurrent), updates payment and booking.
    Use verify_payment_status for a single on-demand check.
    """

    def __init__(self, db: Session, psp_client: Optional[PSPClient] = None):
        self.db = db
        self.payment_repo = PaymentRepository(db)
        self.payment_service = PaymentService(db)
        self.psp_client = psp_client or _default_psp_client()

    async def go(self, batch_size: int = 100) -> None:
        """
        Run check_all_pending_payments in a loop (fire-and-forget). Caller typically does not await.
        """
        while True:
            await self.check_all_pending_payments(batch_size=batch_size)
            await asyncio.sleep(1)

    async def check_all_pending_payments(self, batch_size: int = 100) -> dict:
        """
        Check all pending payments in batches.
        Returns {"checked", "updated", "skipped", "errors", "batches"}.
        """
        pending = self.payment_repo.get_pending_payments()
        logger.info("check_all_pending_payments found %s pending payments", len(pending))

        total_checked = 0
        total_updated = 0
        total_skipped = 0
        total_errors = 0
        batches = 0
        for start in range(0, len(pending), batch_size):
            batch = pending[start : start + batch_size]
            result = await self.check_pending_payments(pending=batch)
            total_checked += result["checked"]
            total_updated += result["updated"]
            total_skipped += result["skipped"]
            total_errors += result["errors"]
            batches += 1

        logger.info(
            "check_all_pending_payments done batches=%s checked=%s updated=%s skipped=%s errors=%s",
            batches, total_checked, total_updated, total_skipped, total_errors,
        )
        return {
            "checked": total_checked,
            "updated": total_updated,
            "skipped": total_skipped,
            "errors": total_errors,
            "batches": batches,
        }

    async def check_pending_payments(self, pending: List[Payment]) -> dict:
        """
        Query PSP for each payment (concurrently) and apply status updates via webhook flow.
        Returns {"checked", "updated", "skipped", "errors"}.
        """
        to_check = [(p, p.payment_reference) for p in pending if p.payment_reference]
        skipped = len(pending) - len(to_check)
        if not to_check:
            logger.info("check_pending_payments checked=0 updated=0 skipped=%s errors=0", skipped)
            return {"checked": 0, "updated": 0, "skipped": skipped, "errors": 0}

        async def fetch_one(payment: Payment, ref: str):
            try:
                result = await self.psp_client.fetch_status(ref)
                return (payment, ref, result, None)
            except Exception as e:
                return (payment, ref, None, e)

        results = await asyncio.gather(*[fetch_one(p, ref) for p, ref in to_check])

        updated = 0
        errors = 0
        for payment, ref, result, err in results:
            if err:
                errors += 1
                logger.warning("check_pending_payments failed payment %s ref=%s: %s", payment.id, ref, err)
                continue
            if result.status == "PENDING":
                continue
            try:
                if self.payment_service.process_payment_webhook(
                    payment_reference=ref,
                    status=result.status,
                    transaction_id=result.transaction_id,
                ):
                    updated += 1
            except Exception as e:
                errors += 1
                logger.warning("check_pending_payments webhook failed payment %s ref=%s: %s", payment.id, ref, e)

        logger.info(
            "check_pending_payments checked=%s updated=%s skipped=%s errors=%s",
            len(to_check), updated, skipped, errors,
        )
        return {"checked": len(to_check), "updated": updated, "skipped": skipped, "errors": errors}

    async def verify_payment_status(
        self,
        payment_id: Optional[str] = None,
        payment_reference: Optional[str] = None,
    ) -> Dict:
        """
        Fetch status of one payment from PSP and apply webhook. Provide payment_id or payment_reference.
        Returns {"success", "payment_id", "previous_status", "new_status", "updated"} or {"success": False, "error"}.
        """
        payment = self._resolve_payment(payment_id, payment_reference)
        if isinstance(payment, dict):
            return payment  # error response

        ref = payment.payment_reference
        if not ref:
            return {
                "success": False,
                "error": "payment has no payment_reference; cannot query PSP",
                "payment_id": str(payment.id),
            }

        previous = getattr(payment.status, "value", payment.status)
        result = await self.psp_client.fetch_status(ref)
        updated = self.payment_service.process_payment_webhook(
            payment_reference=ref,
            status=result.status,
            transaction_id=result.transaction_id,
        )
        return {
            "success": True,
            "payment_id": str(payment.id),
            "payment_reference": ref,
            "previous_status": previous,
            "new_status": result.status,
            "updated": updated,
        }

    def _resolve_payment(
        self,
        payment_id: Optional[str],
        payment_reference: Optional[str],
    ):
        """Resolve payment by id or reference. Returns Payment or error dict."""
        if payment_reference:
            payment = self.payment_repo.get_payment_by_reference(payment_reference)
        elif payment_id:
            try:
                payment = self.payment_repo.get_payment_by_id(uuid_mod.UUID(payment_id))
            except ValueError:
                return {"success": False, "error": "invalid payment_id"}
        else:
            payment = None
        if not payment:
            return {"success": False, "error": "payment not found"}
        return payment
