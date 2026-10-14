"""
Authentication API endpoints.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.users import User
from app.schemas.users import (
    LoginRequest,
    RefreshRequest,
    TokenResponse,
    UserResponse,
)
from app.security.dependencies import get_current_user
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
async def login(
    req: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """
    Authenticate with username and password. Returns an access JWT and refresh token.
    Sets a secure HTTP-only refresh cookie for web clients.
    """
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    tokens = await auth_service.login(
        db=db,
        req=req,
        ip_address=client_ip,
        user_agent=user_agent,
    )
    # Set secure HTTP-only cookie for browser clients
    response.set_cookie(
        key="refresh_token",
        value=tokens.refresh_token,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        max_age=30 * 86400,
    )
    return tokens


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(
    request: Request,
    response: Response,
    req: RefreshRequest | None = None,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """
    Rotate and refresh access token using a refresh token (from body or cookie).
    """
    token_str = (req.refresh_token if req and req.refresh_token else None) or request.cookies.get("refresh_token")
    if not token_str:
        from fastapi import HTTPException
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token required",
        )

    tokens = await auth_service.refresh_access_token(db=db, raw_refresh=token_str)
    response.set_cookie(
        key="refresh_token",
        value=tokens.refresh_token,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        max_age=30 * 86400,
    )
    return tokens


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def logout(
    request: Request,
    req: RefreshRequest | None = None,
    db: AsyncSession = Depends(get_db),
) -> Response:
    """
    Revoke the current refresh token and clear session cookies.
    """
    token_str = (req.refresh_token if req and req.refresh_token else None) or request.cookies.get("refresh_token")
    if token_str:
        await auth_service.logout(db=db, raw_refresh=token_str)
    res = Response(status_code=status.HTTP_204_NO_CONTENT)
    res.delete_cookie(key="refresh_token")
    return res


@router.get("/me", response_model=UserResponse)
async def get_current_user_profile(
    current_user: User = Depends(get_current_user),
) -> User:
    """
    Get profile of the currently authenticated user.
    """
    return current_user
