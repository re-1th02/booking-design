"""Flight-related schemas."""
from pydantic import BaseModel, Field, validator
from typing import List, Optional
from datetime import datetime


class CityInfo(BaseModel):
    """City information."""
    code: str
    name: str


class FlightSegment(BaseModel):
    """Flight segment."""
    flight_instance_id: str
    flight_id: str
    flight_number: str
    origin_city_code: str
    dest_city_code: str
    departure_time: datetime
    arrival_time: datetime
    price_per_seat: float
    seats_available: int


class RouteSegment(BaseModel):
    """Route segment for response."""
    flight_instance_id: str
    flight_number: str
    origin: CityInfo
    destination: CityInfo
    departure_time: str
    arrival_time: str
    duration_minutes: int
    seats_available: int


class Route(BaseModel):
    """Route with segments."""
    route_id: Optional[str] = None
    segments: List[RouteSegment]
    total_duration_minutes: int
    total_price: float
    num_segments: int


class FlightSearchRequest(BaseModel):
    """Flight search request."""
    origin: str = Field(..., min_length=3, max_length=3, description="Origin city IATA code")
    destination: str = Field(..., min_length=3, max_length=3, description="Destination city IATA code")
    date: str = Field(..., description="Flight date (YYYY-MM-DD)")
    num_seats: int = Field(1, ge=1, le=9, description="Number of seats")
    max_hops: int = Field(3, ge=1, le=4, description="Maximum number of segments")
    
    @validator('origin', 'destination')
    def validate_iata_code(cls, v):
        if not v or len(v) != 3:
            raise ValueError('Must be 3-letter IATA code')
        return v.upper()


class FlightSearchResponse(BaseModel):
    """Flight search response."""
    success: bool = True
    data: dict
    meta: dict


class IngestFlightInstance(BaseModel):
    """Flight instance for ingestion."""
    flight_date: str
    seats_available: int
    base_price_per_seat: float
    status: str = "ACTIVE"


class IngestFlightRequest(BaseModel):
    """Ingest flight request."""
    flight_number: str
    origin_code: str
    dest_code: str
    scheduled_departure_time: str  # HH:MM:SS
    scheduled_arrival_time: str  # HH:MM:SS
    total_seats: int
    instances: List[IngestFlightInstance]


class CacheRefreshSearchItem(BaseModel):
    """One search to warm in cache refresh."""
    origin_code: str
    dest_code: str
    flight_date: str  # YYYY-MM-DD
    num_seats: int = 1
    max_hops: int = 3


class CacheRefreshRequest(BaseModel):
    """Request to refresh (warm) route search cache."""
    searches: List[CacheRefreshSearchItem]
    use_threads: bool = False
    batch_size: int = 50
    max_workers: int = 4
