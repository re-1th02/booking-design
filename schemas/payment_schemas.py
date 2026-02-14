"""Payment-related schemas."""
from typing import Optional
from pydantic import BaseModel, Field, model_validator


class PaymentVerifyRequest(BaseModel):
    """Request to verify payment status from PSP."""
    payment_id: Optional[str] = Field(None, description="Payment UUID")
    payment_reference: Optional[str] = Field(None, description="External payment reference")

    @model_validator(mode="after")
    def require_one(self):
        if not self.payment_id and not self.payment_reference:
            raise ValueError("Provide either payment_id or payment_reference")
        return self


class PaymentCheckRequest(BaseModel):
    """Request to run pending payments check (admin)."""
    limit: int = 100
