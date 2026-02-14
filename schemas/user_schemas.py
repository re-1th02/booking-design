"""User request/response schemas."""
from pydantic import BaseModel
from uuid import UUID
from datetime import datetime


class UserResponse(BaseModel):
    """User profile (no password)."""
    id: UUID
    username: str
    email: str
    full_name: str | None
    phone: str | None
    created_at: datetime

    class Config:
        from_attributes = True


class UserMeResponse(BaseModel):
    """GET /users/me response."""
    success: bool = True
    data: UserResponse
