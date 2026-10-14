"""
Device registration and heartbeat endpoints.
"""
from __future__ import annotations

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.users import Device, User, UserRole
from app.schemas.users import (
    DeviceRegisterRequest,
    DeviceResponse,
    HeartbeatRequest,
)
from app.security.dependencies import get_current_user
from app.services import auth as auth_service

router = APIRouter(prefix="/devices", tags=["devices"])


@router.post("/register", response_model=DeviceResponse)
async def register_device(
    req: DeviceRegisterRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DeviceResponse:
    """
    Register a local annotator device or update existing device info.
    """
    device = await auth_service.register_device(
        db=db,
        user_id=current_user.id,
        req=req,
    )
    return DeviceResponse.model_validate(device)


@router.post("/{device_id}/heartbeat", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def device_heartbeat(
    device_id: int,
    req: HeartbeatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """
    Send periodic heartbeat from annotator device.
    """
    await auth_service.record_heartbeat(
        db=db,
        device_id=device_id,
        user_id=current_user.id,
        agent_version=req.agent_version,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("", response_model=list[DeviceResponse])
async def list_devices(
    user_id: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DeviceResponse]:
    """
    List registered devices. Master sees all devices; annotators see only their own.
    """
    stmt = select(Device)
    if current_user.role != UserRole.MASTER.value:
        stmt = stmt.where(Device.user_id == current_user.id)
    elif user_id is not None:
        stmt = stmt.where(Device.user_id == user_id)

    stmt = stmt.order_by(Device.last_heartbeat.desc().nullslast())
    res = await db.execute(stmt)
    devices = list(res.scalars().all())
    return [DeviceResponse.model_validate(d) for d in devices]
