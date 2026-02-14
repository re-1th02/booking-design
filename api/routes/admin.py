"""Admin routes. Delegate to AdminController."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from api.dependencies import get_cache_refresh_service, get_route_cache, verify_admin_token
from controllers.admin_controller import AdminController
from database.connection import get_db
from schemas.flight_schemas import CacheRefreshRequest, IngestFlightRequest
from services.flight_search_refresh_service import FlightSearchRefreshService, SearchSpec
import traceback
import logging

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.post("/flights/ingest")
def ingest_flight(
    request: IngestFlightRequest,
    db: Session = Depends(get_db),
    route_cache=Depends(get_route_cache),
    admin_verified: bool = Depends(verify_admin_token),
):
    """Ingest flight schedule and instances (admin token required). Invalidates route search cache."""
    try:
        controller = AdminController(db, route_cache=route_cache)
        request_data = request.model_dump()
        data = controller.ingest_flight(request_data)
        return {"success": True, "data": data}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(traceback.format_exc())
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(e)}",
        )


@router.post("/payments/check")
async def check_pending_payments(
    db: Session = Depends(get_db),
    admin_verified: bool = Depends(verify_admin_token),
    limit: int = 100,
):
    """Run payment checker: fetch pending payments from DB and sync their status from PSP. Admin only. Query param: limit (default 100, max 500)."""
    limit = max(1, min(limit, 500))
    try:
        from services.payment_checker import PaymentChecker
        checker = PaymentChecker(db)
        result = await checker.check_pending_payments(limit=limit)
        return {"success": True, "data": result}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(e)}",
        )


@router.post("/cache/refresh")
def refresh_route_cache(
    request: CacheRefreshRequest,
    db: Session = Depends(get_db),
    route_cache=Depends(get_route_cache),
    admin_verified: bool = Depends(verify_admin_token),
):
    """Warm route search cache for the given searches (top 10 cheapest + fastest each). Admin token required."""
    try:
        if not route_cache.is_available:
            return {"success": True, "data": {"refreshed": 0, "errors": 0, "skipped": len(request.searches), "message": "Redis not available"}}
        specs = [
            SearchSpec(
                origin_code=s.origin_code.upper(),
                dest_code=s.dest_code.upper(),
                flight_date=datetime.strptime(s.flight_date, "%Y-%m-%d").date(),
                num_seats=s.num_seats,
                max_hops=s.max_hops,
            )
            for s in request.searches
        ]
        service = FlightSearchRefreshService(
            db=db,
            route_cache=route_cache,
            batch_size=request.batch_size,
            use_threads=request.use_threads,
            max_workers=request.max_workers,
        )
        result = service.refresh_searches(specs)
        return {"success": True, "data": result}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(e)}",
        )


@router.post("/cache/refresh/prioritized")
def refresh_route_cache_prioritized(
    flight_search_refresh_service: FlightSearchRefreshService = Depends(get_cache_refresh_service),
    route_cache=Depends(get_route_cache),
    admin_verified: bool = Depends(verify_admin_token),
    limit_invalidated: int = 500,
    limit_hot_stale: int = 200,
):
    """
    Refresh cache for stored keys: first invalidated (by flight ingest), then frequently accessed and stale.
    Uses Redis published set, access counts, and invalidated set. Admin token required.
    """
    try:
        if not route_cache.is_available:
            return {"success": True, "data": {"refreshed": 0, "errors": 0, "skipped": 0, "specs_fetched": 0, "message": "Redis not available"}}
        result = flight_search_refresh_service.refresh_prioritized(
            limit_invalidated=max(1, min(limit_invalidated, 2000)),
            limit_hot_stale=max(1, min(limit_hot_stale, 1000)),
        )
        return {"success": True, "data": result}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(e)}",
        )
