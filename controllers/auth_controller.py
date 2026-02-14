"""Auth controller: login, register."""
import logging
from sqlalchemy.orm import Session
from repositories.user_repository import UserRepository
from services.auth_service import hash_password, verify_password, create_token_for_user

logger = logging.getLogger(__name__)


class AuthController:
    """Handles auth operations."""

    def __init__(self, db: Session):
        self.db = db
        self.user_repo = UserRepository(db)

    def login(self, username: str, password: str) -> dict:
        """
        Authenticate user and return token payload.
        Returns dict with access_token, expires_in_minutes.
        Raises ValueError if credentials invalid.
        """
        logger.info("login username=%s", username)
        user = self.user_repo.get_by_username(username)
        if not user or not verify_password(password, user.encrypted_password):
            logger.warning("login failed invalid credentials for username=%s", username)
            raise ValueError("Invalid username or password")
        token, expires_minutes = create_token_for_user(str(user.id))
        logger.info("login success user_id=%s", user.id)
        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_in_minutes": expires_minutes,
        }

    def register(
        self,
        username: str,
        email: str,
        password: str,
        full_name: str | None = None,
        phone: str | None = None,
    ) -> dict:
        """
        Register new user and return token payload.
        Returns dict with access_token, expires_in_minutes, user (id, username, email).
        Raises ValueError if username or email already exists.
        """
        logger.info("register username=%s email=%s", username, email)
        if self.user_repo.get_by_username(username):
            logger.warning("register failed username already taken: %s", username)
            raise ValueError("Username already taken")
        if self.user_repo.get_by_email(email):
            logger.warning("register failed email already registered: %s", email)
            raise ValueError("Email already registered")
        hashed = hash_password(password)
        user = self.user_repo.create(
            username=username,
            email=email,
            encrypted_password=hashed,
            full_name=full_name,
            phone=phone,
        )
        token, expires_minutes = create_token_for_user(str(user.id))
        logger.info("register success user_id=%s username=%s", user.id, user.username)
        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_in_minutes": expires_minutes,
            "user": {
                "id": str(user.id),
                "username": user.username,
                "email": user.email,
            },
        }
