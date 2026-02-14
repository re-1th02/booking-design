"""Error response schemas."""
from pydantic import BaseModel
from typing import Optional


class ErrorResponse(BaseModel):
    """Error response."""
    success: bool = False
    error: str
    detail: Optional[str] = None
    code: Optional[str] = None
