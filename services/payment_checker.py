"""Payment checker: fetch pending payments, sync status from PSP (asyncio)."""
import asyncio
import logging
from typing import List, Optional

from sqlalchemy.orm import Session

from gateways.psp_client import PSPClient
from models.payment import Payment
from repositories.payment_repository import PaymentRepository
from services.payment_service import PaymentService

logger = logging.getLogger(__name__)


class PaymentChecker:
    """
    1. Fetches pending payments from DB.
    2. Fetches their status from PSP regularly (async, concurrent when checking many).
    3. Outside can call verify_payment_status to fetch and update a single payment from PSP.
    """

    def __init__(self, db: Session, psp_client: Optional[PSPClient] = None):
        self.db = db
        self.payment_repo = PaymentRepository(db)
        self.payment_service = PaymentService(db)
        self.psp_client = psp_client or self._default_psp_client()

    def _default_psp_client(self) -> PSPClient:
        try:
            from config import settings
            return PSPClient(
                base_url=settings.PSP_STATUS_URL,
                api_key=settings.PSP_API_KEY,
            )
        except Exception:
            return PSPClient()

    async def go(self, batch_size: int = 100) -> asyncio.Task[dict]:
        """
        Run check_all_pending_payments in the background (fire-and-forget).
        Checks all pending payments in batches until none remain.
        Returns the asyncio Task; caller can await it or ignore to run in background.
        """
        while True:
            await self.check_all_pending_payments(batch_size=batch_size)
            await asyncio.sleep(1)

    async def check_all_pending_payments(self, batch_size: int = 100) -> dict:
        """
        Check all pending payments in batches until none remain.
        Returns aggregated {"checked", "updated", "skipped", "errors", "batches"}.
        """
        total_checked = 0
        total_updated = 0
        total_skipped = 0
        total_errors = 0
        batches = 0
        pending = self.payment_repo.get_pending_payments()
        logger.info("check_all_pending_payments found %s pending payments", len(pending))    
        for batch in range(0, len(pending), batch_size):
            result = await self.check_pending_payments(pending=pending[batch:batch+batch_size])
            total_checked += result["checked"]
            total_updated += result["updated"]
            total_skipped += result["skipped"]
            total_errors += result["errors"]
        logger.info("check_all_pending_payments done batches=%s checked=%s updated=%s skipped=%s errors=%s", batches, total_checked, total_updated, total_skipped, total_errors)
        return {"checked": total_checked, "updated": total_updated, "skipped": total_skipped, "errors": total_errors, "batches": batches}

    async def check_pending_payments(self, pending: List[Payment]) -> dict:
        """
        Fetch all pending payments from DB, query PSP for each (concurrently), and update status (and booking).
        Call this regularly (e.g. cron or background job).
        Returns {"checked": int, "updated": int, "skipped": int, "errors": int}.
        """
        
        to_check = [(p, p.payment_reference) for p in pending if p.payment_reference]
        skipped = len(pending) - len(to_check)
        if not to_check:
            logger.info("check_pending_payments checked=0 updated=0 skipped=%s errors=0", skipped)
            return {"checked": 0, "updated": 0, "skipped": skipped, "errors": 0}

        # Concurrent PSP status fetch for all pending with a reference
        async def fetch_one(payment, ref: str):
            try:
                result = await self.psp_client.fetch_status(ref)
                return (payment, ref, result, None)
            except Exception as e:
                return (payment, ref, None, e)

        tasks = [fetch_one(p, ref) for p, ref in to_check]
        results = await asyncio.gather(*tasks, return_exceptions=False)

        updated = 0
        errors = 0
        for item in results:
            payment, ref, result, err = item
            if err:
                errors += 1
                logger.warning("check_pending_payments failed for payment %s ref=%s: %s", payment.id, ref, err)
                continue
            if result.status == "PENDING":
                continue
            try:
                ok = self.payment_service.process_payment_webhook(
                    payment_reference=ref,
                    status=result.status,
                    transaction_id=result.transaction_id,
                )
                if ok:
                    updated += 1
            except Exception as e:
                errors += 1
                logger.warning("check_pending_payments webhook failed for payment %s ref=%s: %s", payment.id, ref, e)

        checked = len(to_check)
        logger.info("check_pending_payments checked=%s updated=%s skipped=%s errors=%s", checked, updated, skipped, errors)
        return {"checked": checked, "updated": updated, "skipped": skipped, "errors": errors}

    async def verify_payment_status(
        self,
        payment_id: Optional[str] = None,
        payment_reference: Optional[str] = None,
    ) -> dict:
        """
        Fetch and update the status of one payment from PSP (on-demand ping).
        Provide either payment_id (UUID) or payment_reference.
        Returns {"success": bool, "payment_id": str, "previous_status": str, "new_status": str, "updated": bool}.
        """
        import uuid as uuid_mod
        payment = None
        if payment_reference:
            payment = self.payment_repo.get_payment_by_reference(payment_reference)
        elif payment_id:
            try:
                pid = uuid_mod.UUID(payment_id)
                payment = self.payment_repo.get_payment_by_id(pid)
            except ValueError:
                return {"success": False, "error": "invalid payment_id"}
        if not payment:
            return {"success": False, "error": "payment not found"}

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
