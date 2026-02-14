"""User model."""
from sqlalchemy import Column, String, Index
from sqlalchemy.orm import relationship
from database.connection import Base
from models.base import BaseModel


class User(Base, BaseModel):
    """User model."""
    __tablename__ = "users"
    
    username = Column(String(50), unique=True, nullable=False, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    encrypted_password = Column(String(255), nullable=False)
    full_name = Column(String(100))
    phone = Column(String(20))
    
    # Relationships
    bookings = relationship("Booking", back_populates="user")
    
    __table_args__ = (
        Index('idx_user_username', 'username'),
        Index('idx_user_email', 'email'),
    )
