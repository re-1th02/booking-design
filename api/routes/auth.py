"""Auth routes: login, register. Delegate to AuthController."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from database.connection import get_db
from controllers.auth_controller import AuthController
from schemas.auth_schemas import LoginRequest, RegisterRequest, LoginResponse, TokenResponse

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login", response_model=LoginResponse)
def login(request: LoginRequest, db: Session = Depends(get_db)):
    """Login with username and password. Returns JWT access_token."""
    try:
        controller = AuthController(db)
        data = controller.login(username=request.username, password=request.password)
        return LoginResponse(
            success=True,
            data=TokenResponse(
                access_token=data["access_token"],
                token_type=data["token_type"],
                expires_in_minutes=data["expires_in_minutes"],
            ),
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))


@router.post("/register")
def register(request: RegisterRequest, db: Session = Depends(get_db)):
    """Register new user. Returns JWT and user info."""
    try:
        controller = AuthController(db)
        data = controller.register(
            username=request.username,
            email=request.email,
            password=request.password,
            full_name=request.full_name,
            phone=request.phone,
        )
        return {"success": True, "data": data}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
