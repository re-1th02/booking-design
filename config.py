"""Application configuration."""
from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    """Application settings."""
    
    # Database
    DATABASE_URL: str
    DB_POOL_SIZE: int = 20
    DB_MAX_OVERFLOW: int = 30
    DB_POOL_RECYCLE_SECONDS: int = 1800  # Recycle connections after 30 min (avoid stale)
    DB_POOL_TIMEOUT_SECONDS: int = 30

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    ROUTE_CACHE_TTL_SECONDS: int = 86400  # 24h for route search cache
    
    # JWT (required only for app; workers like cache-refresh/payment-checker can use default)
    SECRET_KEY: str = "change-me-in-production"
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
