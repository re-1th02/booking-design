"""API dependencies."""
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session
from database.connection import get_db
from config import settings
from utils.jwt import decode_access_token
from repositories.user_repository import UserRepository
from models.user import User
import logging

logger = logging.getLogger(__name__)

import uuid


def get_current_user(
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> User:
    """
    Decode JWT from Authorization: Bearer <token> and return the User.
    Raises 401 if missing or invalid.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header required (Bearer <token>)",
        )
    token = authorization[7:]
    user_id_str = decode_access_token(token)
    if not user_id_str:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )
    try:
        user_id = uuid.UUID(user_id_str)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    user_repo = UserRepository(db)
    user = user_repo.get_by_id(user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return user


def get_current_user_id(
    user: User = Depends(get_current_user),
) -> uuid.UUID:
    """Return current user's id (for backward compatibility)."""
    return user.id


def verify_admin_token(
    authorization: str | None = Header(None),
) -> bool:
    """Verify admin token."""
    logger.info(f'{authorization}: {settings.ADMIN_TOKEN}')
    if not authorization or not authorization.startswith("Bearer "):
        logger.info("Admin auth: header missing or not Bearer")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header required",
        )
    token = authorization[7:].strip()
    if token == settings.ADMIN_TOKEN:
        logger.info("Admin auth: token valid")
        return True
    logger.info("Admin auth: token invalid")
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid admin token")
