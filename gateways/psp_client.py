"""PSP (Payment Service Provider) client: async fetch payment status."""
import logging
import uuid
from typing import Optional
import asyncio
import random
logger = logging.getLogger(__name__)


class PSPStatusResult:
    """Result of a PSP status check."""
    __slots__ = ("status", "transaction_id")

    def __init__(self, status: str, transaction_id: Optional[str] = None):
        # Normalize: SUCCESS -> CONFIRMED for our enum
        self.status = (status or "PENDING").upper()
        if self.status == "SUCCESS":
            self.status = "CONFIRMED"
        self.transaction_id = transaction_id


class PSPClient:
    """
    Fetches payment status from the PSP asynchronously.
    If PSP_STATUS_URL is set, calls the provider; otherwise returns PENDING (stub).
    """

    def __init__(self, base_url: Optional[str] = None, api_key: Optional[str] = None):
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key or ""
        self.cancelled_payments = set()
    
    async def create_payment(self, payment_details: dict) -> str:
        return {
            "payment_reference": uuid.uuid4().hex
        }

    async def fetch_status(self, payment_reference: str) -> PSPStatusResult:
        await asyncio.sleep(random.randint(1, 10))
        if payment_reference in self.cancelled_payments:
            return PSPStatusResult(status="FAILED")
        return PSPStatusResult(status=random.choice(["CONFIRMED", "FAILED"]))
    
    async def cancel_payment(self, payment_reference: str) -> bool:
        if payment_reference in self.cancelled_payments:
            return True
        self.cancelled_payments.add(payment_reference)
        await asyncio.sleep(1)
        return True