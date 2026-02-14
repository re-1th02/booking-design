"""Flight routes. Delegate to FlightController."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from api.dependencies import get_route_cache
from controllers.flight_controller import FlightController
from database.connection import get_db
from schemas.flight_schemas import FlightSearchResponse
from utils.errors import CityNotFoundError

router = APIRouter(prefix="/api/v1/flights", tags=["flights"])


@router.get("/search", response_model=FlightSearchResponse)
def search_flights(
    origin: str,
    destination: str,
    date: str,
    num_seats: int = 1,
    max_hops: int = 3,
    sort_by: Literal["cheapest", "fastest"] = "cheapest",
    db: Session = Depends(get_db),
    route_cache=Depends(get_route_cache),
):
    """Search flights between origin and destination (direct + indirect). sort_by: cheapest | fastest."""
    try:
        controller = FlightController(db, route_cache=route_cache)
        result = controller.search(
            origin=origin,
            destination=destination,
            date=date,
            num_seats=num_seats,
            max_hops=max_hops,
            sort_by=sort_by,
        )
        return FlightSearchResponse(
            success=True,
            data={"routes": result["routes"], "total_routes": result["total_routes"]},
            meta={
                "search_time_ms": result["search_time_ms"],
                "max_hops_searched": result["max_hops_searched"],
                "sort_by": result.get("sort_by", "cheapest"),
            },
        )
    except CityNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e.detail))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(e)}",
        )
