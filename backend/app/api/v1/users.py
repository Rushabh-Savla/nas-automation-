"""
User management endpoints (Master admin only, with self-inspection for annotators).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.users import User, UserRole
from app.schemas.users import (
    UserCreate,
    UserListResponse,
    UserPasswordReset,
    UserResponse,
    UserUpdate,
)
from app.security.dependencies import get_current_user, require_master
from app.services import auth as auth_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=UserListResponse, dependencies=[Depends(require_master)])
async def list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    role: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    search: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> UserListResponse:
    """
    List users with pagination, role filtering, and search. (Master only)
    """
    stmt = select(User)
    count_stmt = select(func.count(User.id))

    if role:
        stmt = stmt.where(User.role == role)
        count_stmt = count_stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)
        count_stmt = count_stmt.where(User.is_active == is_active)
    if search:
        pattern = f"%{search}%"
        cond = User.username.ilike(pattern) | User.display_name.ilike(pattern)
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total_res = await db.execute(count_stmt)
    total = total_res.scalar_one()

    offset = (page - 1) * page_size
    stmt = stmt.order_by(User.id.asc()).offset(offset).limit(page_size)
    items_res = await db.execute(stmt)
    items = list(items_res.scalars().all())

    return UserListResponse(
        items=[UserResponse.model_validate(u) for u in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    data: UserCreate,
    current_user: User = Depends(require_master),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """
    Create a new user account. (Master only)
    """
    user = await auth_service.create_user(
        db=db,
        data=data,
        actor_user_id=current_user.id,
    )
    return UserResponse.model_validate(user)


@router.get("/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """
    Get user by ID. Master can view any user; annotators can view only themselves.
    """
    if current_user.role != UserRole.MASTER.value and current_user.id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot view details of other users",
        )

    res = await db.execute(select(User).where(User.id == user_id))
    user: User | None = res.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return UserResponse.model_validate(user)


@router.patch("/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: int,
    data: UserUpdate,
    current_user: User = Depends(require_master),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """
    Update a user's details, role, or active status. (Master only)
    """
    user = await auth_service.update_user(
        db=db,
        user_id=user_id,
        data=data,
        actor_user_id=current_user.id,
    )
    return UserResponse.model_validate(user)


@router.post("/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def reset_password(
    user_id: int,
    data: UserPasswordReset,
    current_user: User = Depends(require_master),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """
    Administrative password reset. Revokes all current sessions. (Master only)
    """
    await auth_service.reset_user_password(
        db=db,
        user_id=user_id,
        new_password=data.new_password,
        actor_user_id=current_user.id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{user_id}/revoke-sessions", status_code=status.HTTP_200_OK)
async def revoke_sessions(
    user_id: int,
    current_user: User = Depends(require_master),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Revoke all active sessions for a user. (Master only)
    """
    revoked_count = await auth_service.revoke_user_sessions(
        db=db,
        user_id=user_id,
        actor_user_id=current_user.id,
    )
    return {"message": "Sessions revoked", "revoked_count": revoked_count}
