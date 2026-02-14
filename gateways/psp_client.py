"""PSP (Payment Service Provider) client: async fetch payment status."""
import logging
import uuid
from typing import Optional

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
    
    async def create_payment(self, payment_details: dict) -> str:
        return {
            "payment_reference": uuid.uuid4().hex
        }

    async def fetch_status(self, payment_reference: str) -> PSPStatusResult:
        """
        Fetch current status for a payment from the PSP.
        Returns status (PENDING, CONFIRMED, FAILED) and optional transaction_id.
        """
        if not self.base_url:
            logger.debug("PSP stub: no PSP_STATUS_URL, returning PENDING for ref=%s", payment_reference)
            return PSPStatusResult(status="PENDING")

        try:
            import httpx
            url = f"{self.base_url}/status"
            params = {"reference": payment_reference}
            headers = {}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
                headers["X-API-Key"] = self.api_key
            async with httpx.AsyncClient(timeout=10.0) as client:
                r = await client.get(url, params=params, headers=headers or None)
            r.raise_for_status()
            data = r.json()
            status = data.get("status", "PENDING")
            txn_id = data.get("transaction_id")
            return PSPStatusResult(status=status, transaction_id=txn_id)
        except Exception as e:
            logger.warning("PSP fetch_status failed for ref=%s: %s", payment_reference, e)
            return PSPStatusResult(status="PENDING")
