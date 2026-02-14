"""Auth service: login, register, password hashing."""
import logging
import bcrypt
from config import settings
from utils.jwt import create_access_token
from datetime import timedelta

logger = logging.getLogger(__name__)


def hash_password(password: str) -> str:
    """Hash a plain password with bcrypt."""
    logger.debug("Hashing password")
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    """Verify plain password against bcrypt hash."""
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def create_token_for_user(user_id: str) -> tuple[str, int]:
    """Create JWT for user. Returns (access_token, expires_in_minutes)."""
    logger.debug("Creating token for user_id=%s", user_id)
    expires_minutes = settings.ACCESS_TOKEN_EXPIRE_MINUTES
    delta = timedelta(minutes=expires_minutes)
    token = create_access_token(subject=str(user_id), expires_delta=delta)
    return token, expires_minutes
