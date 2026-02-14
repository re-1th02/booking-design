"""User repository."""
from sqlalchemy.orm import Session
from typing import Optional
from models.user import User


class UserRepository:
    """Repository for user operations."""

    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, user_id) -> Optional[User]:
        """Get user by id."""
        return self.db.query(User).filter(User.id == user_id).first()

    def get_by_username(self, username: str) -> Optional[User]:
        """Get user by username."""
        return self.db.query(User).filter(User.username == username).first()

    def get_by_email(self, email: str) -> Optional[User]:
        """Get user by email."""
        return self.db.query(User).filter(User.email == email).first()

    def create(
        self,
        username: str,
        email: str,
        encrypted_password: str,
        full_name: Optional[str] = None,
        phone: Optional[str] = None,
    ) -> User:
        """Create a new user."""
        user = User(
            username=username,
            email=email,
            encrypted_password=encrypted_password,
            full_name=full_name,
            phone=phone,
        )
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user
