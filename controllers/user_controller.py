"""User controller: get/update current user."""
import logging
from sqlalchemy.orm import Session
from uuid import UUID
from repositories.user_repository import UserRepository

logger = logging.getLogger(__name__)


class UserController:
    """Handles user profile operations."""

    def __init__(self, db: Session):
        self.db = db
        self.user_repo = UserRepository(db)

    def get_me(self, user_id: UUID) -> dict:
        """Get current user profile. Raises ValueError if user not found."""
        logger.info("get_me user_id=%s", user_id)
        user = self.user_repo.get_by_id(user_id)
        if not user:
            logger.warning("get_me user not found: %s", user_id)
            raise ValueError("User not found")
        return {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "full_name": user.full_name,
            "phone": user.phone,
            "created_at": user.created_at,
        }
