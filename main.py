"""Main FastAPI application."""
import sys
import time
import logging
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from api.routes import auth, user, flight, booking, admin, payment
from config import settings

# Configure logging so app loggers appear in Docker (stderr, level from LOG_LEVEL)
log_level = getattr(logging, str(settings.LOG_LEVEL).upper(), logging.INFO)
log_format = "%(asctime)s %(levelname)s %(name)s: %(message)s"
handler = logging.StreamHandler(sys.stderr)
handler.setLevel(log_level)
handler.setFormatter(logging.Formatter(log_format))
root = logging.getLogger()
root.handlers = []
root.addHandler(handler)
root.setLevel(log_level)
for name in ("controllers", "services", "api"):
    logging.getLogger(name).setLevel(log_level)

logger = logging.getLogger(__name__)

# Create FastAPI app
app = FastAPI(
    title="Flight Booking System API",
    description="Flight booking system for Indigo airline",
    version="1.0.0"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Request timing middleware
@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    """Add process time header to responses."""
    start_time = time.time()
    response = await call_next(request)
    process_time = time.time() - start_time
    response.headers["X-Process-Time"] = str(process_time)
    return response


# Exception handlers
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global exception handler."""
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "success": False,
            "error": "Internal server error",
            "detail": str(exc) if settings.ENVIRONMENT == "development" else "An error occurred"
        }
    )


# Health check endpoint
@app.get("/health")
def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "environment": settings.ENVIRONMENT
    }


# Include routers
app.include_router(auth.router)
app.include_router(user.router)
app.include_router(flight.router)
app.include_router(booking.router)
app.include_router(admin.router)
app.include_router(payment.router)


@app.get("/")
def root():
    """Root endpoint."""
    return {
        "message": "Flight Booking System API",
        "version": "1.0.0",
        "docs": "/docs"
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.ENVIRONMENT == "development"
    )
