"""
Audit event log endpoints (Master admin only).
"""
from __future__ import annotations

from datetime import datetime
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.users import AuditEvent
from app.schemas.users import AuditEventListResponse, AuditEventResponse
from app.security.dependencies import require_master

router = APIRouter(prefix="/audit-events", tags=["audit"])


@router.get("", response_model=AuditEventListResponse, dependencies=[Depends(require_master)])
async def list_audit_events(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    event_type: str | None = Query(default=None),
    actor_user_id: int | None = Query(default=None),
    target_type: str | None = Query(default=None),
    target_id: int | None = Query(default=None),
    since: datetime | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> AuditEventListResponse:
    """
    Query append-only audit logs with filters and pagination. (Master only)
    """
    stmt = select(AuditEvent)
    count_stmt = select(func.count(AuditEvent.id))

    if event_type:
        stmt = stmt.where(AuditEvent.event_type == event_type)
        count_stmt = count_stmt.where(AuditEvent.event_type == event_type)
    if actor_user_id is not None:
        stmt = stmt.where(AuditEvent.actor_user_id == actor_user_id)
        count_stmt = count_stmt.where(AuditEvent.actor_user_id == actor_user_id)
    if target_type:
        stmt = stmt.where(AuditEvent.target_type == target_type)
        count_stmt = count_stmt.where(AuditEvent.target_type == target_type)
    if target_id is not None:
        stmt = stmt.where(AuditEvent.target_id == target_id)
        count_stmt = count_stmt.where(AuditEvent.target_id == target_id)
    if since is not None:
        stmt = stmt.where(AuditEvent.occurred_at >= since)
        count_stmt = count_stmt.where(AuditEvent.occurred_at >= since)

    total_res = await db.execute(count_stmt)
    total = total_res.scalar_one()

    offset = (page - 1) * page_size
    stmt = stmt.order_by(AuditEvent.occurred_at.desc()).offset(offset).limit(page_size)
    items_res = await db.execute(stmt)
    items = list(items_res.scalars().all())

    return AuditEventListResponse(
        items=[AuditEventResponse.model_validate(e) for e in items],
        total=total,
        page=page,
        page_size=page_size,
    )
