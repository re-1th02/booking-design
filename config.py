"""Application configuration."""
from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    """Application settings."""
    
    # Database
    DATABASE_URL: str
    
    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    ROUTE_CACHE_TTL_SECONDS: int = 86400  # 24h for route search cache
    
    # JWT
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    
    # Admin
    ADMIN_TOKEN: str = "admin-token"
    
    # App
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"
    
    # Booking
    BOOKING_EXPIRY_MINUTES: int = 15

    # PSP (Payment Service Provider) for status checks
    PSP_STATUS_URL: Optional[str] = None  # e.g. https://psp.example.com/api/status
    PSP_API_KEY: Optional[str] = None

    class Config:
        env_file = ".env"
        case_sensitive = True


settings = Settings()
