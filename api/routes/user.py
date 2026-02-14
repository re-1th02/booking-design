"""User routes: get/update me. Delegate to UserController."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from database.connection import get_db
from api.dependencies import get_current_user
from controllers.user_controller import UserController
from schemas.user_schemas import UserMeResponse, UserResponse
from models.user import User

router = APIRouter(prefix="/api/v1/users", tags=["users"])


@router.get("/me", response_model=UserMeResponse)
def get_me(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get current user profile (requires JWT)."""
    try:
        controller = UserController(db)
        data = controller.get_me(current_user.id)
        return UserMeResponse(success=True, data=UserResponse(**data))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
