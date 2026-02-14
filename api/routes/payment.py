"""Payment routes: verify status from PSP."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database.connection import get_db
from schemas.payment_schemas import PaymentVerifyRequest
from services.payment_checker_service import PaymentCheckerService

router = APIRouter(prefix="/api/v1/payments", tags=["payments"])


@router.post("/verify")
async def verify_payment_status(
    request: PaymentVerifyRequest,
    db: Session = Depends(get_db),
):
    """
    Fetch and update the status of a payment from the PSP (on-demand).
    Provide either payment_id or payment_reference.
    """
    try:
        checker = PaymentCheckerService(db)
        result = await checker.verify_payment_status(
            payment_id=request.payment_id,
            payment_reference=request.payment_reference,
        )
        if not result.get("success"):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=result.get("error", "Not found"),
            )
        return {"success": True, "data": result}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(e)}",
        )
