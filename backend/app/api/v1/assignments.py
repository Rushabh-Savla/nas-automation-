"""
Assignment management and agent manifest endpoints.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.models.catalog import (
    ActiveImageReservation,
    Assignment,
    AssignmentItem,
    AssignmentStatus,
    Dataset,
    Image,
    ItemDisposition,
    ItemStatus,
)
from app.models.users import User, UserRole
from app.schemas.catalog import (
    AssignmentCreateBatch,
    AssignmentCreateExactRange,
    AssignmentDetailResponse,
    AssignmentItemResponse,
    AssignmentManifestItem,
    AssignmentManifestResponse,
    AssignmentResponse,
    ItemDispositionUpdate,
)
from app.security.dependencies import get_current_user, require_master
from app.services import catalog as catalog_service

router = APIRouter(prefix="/assignments", tags=["assignments"])


@router.post("/range", response_model=AssignmentResponse, status_code=status.HTTP_201_CREATED)
async def assign_exact_range(
    req: AssignmentCreateExactRange,
    current_user: User = Depends(require_master),
    db: AsyncSession = Depends(get_db),
) -> AssignmentResponse:
    """Mode A: Assign exact inclusive image range (Master only)."""
    assignment = await catalog_service.assign_exact_range(
        db=db,
        req=req,
        created_by_user_id=current_user.id,
    )
    return AssignmentResponse.model_validate(assignment)


@router.post("/batch", response_model=AssignmentResponse, status_code=status.HTTP_201_CREATED)
async def assign_batch(
    req: AssignmentCreateBatch,
    current_user: User = Depends(require_master),
    db: AsyncSession = Depends(get_db),
) -> AssignmentResponse:
    """Mode B: Allocate next available batch (Master only)."""
    assignment = await catalog_service.assign_batch(
        db=db,
        req=req,
        created_by_user_id=current_user.id,
    )
    return AssignmentResponse.model_validate(assignment)


@router.get("", response_model=list[AssignmentResponse])
async def list_assignments(
    dataset_id: int | None = Query(default=None),
    user_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AssignmentResponse]:
    """List assignments. Master sees all; annotators see only their own."""
    stmt = select(Assignment)
    if current_user.role != UserRole.MASTER.value:
        stmt = stmt.where(Assignment.user_id == current_user.id)
    elif user_id is not None:
        stmt = stmt.where(Assignment.user_id == user_id)

    if dataset_id is not None:
        stmt = stmt.where(Assignment.dataset_id == dataset_id)
    if status is not None:
        stmt = stmt.where(Assignment.status == status)

    stmt = stmt.order_by(Assignment.id.desc())
    res = await db.execute(stmt)
    assignments = list(res.scalars().all())
    return [AssignmentResponse.model_validate(a) for a in assignments]


@router.get("/my/active", response_model=AssignmentManifestResponse)
async def get_my_active_assignment(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AssignmentManifestResponse:
    """Get active assignment manifest for the authenticated annotator."""
    stmt = (
        select(Assignment)
        .where(Assignment.user_id == current_user.id, Assignment.status == AssignmentStatus.ACTIVE.value)
        .order_by(Assignment.id.desc())
        .limit(1)
        .options(selectinload(Assignment.items).selectinload(AssignmentItem.image))
    )
    res = await db.execute(stmt)
    asgn = res.scalar_one_or_none()
    if not asgn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active assignment found")

    ds_res = await db.execute(select(Dataset).where(Dataset.id == asgn.dataset_id))
    dataset = ds_res.scalar_one()

    manifest_items = [
        AssignmentManifestItem(
            image_id=item.image.id,
            catalog_position=item.catalog_position,
            relative_path=item.image.relative_path,
            filename=item.image.filename,
            file_size=item.image.file_size,
            sha256=item.image.sha256,
            item_status=item.status,
            disposition=item.disposition,
        )
        for item in asgn.items
    ]

    return AssignmentManifestResponse(
        assignment_id=asgn.id,
        dataset_id=asgn.dataset_id,
        dataset_name=dataset.name,
        nas_root_path=dataset.nas_path,
        generation=asgn.generation,
        user_id=asgn.user_id,
        status=asgn.status,
        items=manifest_items,
    )


@router.get("/{assignment_id}", response_model=AssignmentDetailResponse)
async def get_assignment_detail(
    assignment_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AssignmentDetailResponse:
    """Get assignment details and individual items."""
    stmt = (
        select(Assignment)
        .where(Assignment.id == assignment_id)
        .options(selectinload(Assignment.items))
    )
    res = await db.execute(stmt)
    asgn = res.scalar_one_or_none()
    if not asgn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")

    if current_user.role != UserRole.MASTER.value and asgn.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    return AssignmentDetailResponse(
        id=asgn.id,
        dataset_id=asgn.dataset_id,
        revision_id=asgn.revision_id,
        user_id=asgn.user_id,
        mode=asgn.mode,
        start_pos=asgn.start_pos,
        end_pos=asgn.end_pos,
        image_count=asgn.image_count,
        status=asgn.status,
        generation=asgn.generation,
        created_by_user_id=asgn.created_by_user_id,
        created_at=asgn.created_at,
        updated_at=asgn.updated_at,
        items=[AssignmentItemResponse.model_validate(it) for it in asgn.items],
    )


@router.get("/{assignment_id}/manifest", response_model=AssignmentManifestResponse)
async def get_assignment_manifest(
    assignment_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AssignmentManifestResponse:
    """
    Get authorized work manifest for local agent on annotator PC.
    Includes generation fencing token, NAS path, and image list.
    """
    stmt = (
        select(Assignment)
        .where(Assignment.id == assignment_id)
        .options(selectinload(Assignment.items).selectinload(AssignmentItem.image))
    )
    res = await db.execute(stmt)
    asgn = res.scalar_one_or_none()
    if not asgn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")

    if current_user.role != UserRole.MASTER.value and asgn.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    ds_res = await db.execute(select(Dataset).where(Dataset.id == asgn.dataset_id))
    dataset = ds_res.scalar_one()

    manifest_items = [
        AssignmentManifestItem(
            image_id=item.image.id,
            catalog_position=item.catalog_position,
            relative_path=item.image.relative_path,
            filename=item.image.filename,
            file_size=item.image.file_size,
            sha256=item.image.sha256,
            item_status=item.status,
            disposition=item.disposition,
        )
        for item in asgn.items
    ]

    return AssignmentManifestResponse(
        assignment_id=asgn.id,
        dataset_id=asgn.dataset_id,
        dataset_name=dataset.name,
        nas_root_path=dataset.nas_path,
        generation=asgn.generation,
        user_id=asgn.user_id,
        status=asgn.status,
        items=manifest_items,
    )


@router.post("/{assignment_id}/cancel", response_model=AssignmentResponse)
async def cancel_assignment(
    assignment_id: int,
    current_user: User = Depends(require_master),
    db: AsyncSession = Depends(get_db),
) -> AssignmentResponse:
    """Cancel assignment and release active reservations. (Master only)"""
    asgn = await catalog_service.cancel_assignment(
        db=db,
        assignment_id=assignment_id,
        actor_user_id=current_user.id,
    )
    return AssignmentResponse.model_validate(asgn)


@router.post("/{assignment_id}/reassign", response_model=AssignmentResponse)
async def reassign_assignment(
    assignment_id: int,
    new_user_id: int = Query(...),
    current_user: User = Depends(require_master),
    db: AsyncSession = Depends(get_db),
) -> AssignmentResponse:
    """Reassign assignment to another user and fence previous lease. (Master only)"""
    asgn = await catalog_service.reassign_assignment(
        db=db,
        assignment_id=assignment_id,
        new_user_id=new_user_id,
        actor_user_id=current_user.id,
    )
    return AssignmentResponse.model_validate(asgn)


@router.patch("/{assignment_id}/items/{item_id}/disposition", response_model=AssignmentItemResponse)
async def update_item_disposition(
    assignment_id: int,
    item_id: int,
    req: ItemDispositionUpdate,
    generation: int = Query(..., description="Agent lease generation token for fencing"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AssignmentItemResponse:
    """
    Explicitly declare image disposition (e.g. BACKGROUND_NEGATIVE, ANNOTATED).
    Enforces lease generation fencing: stale agent leases are rejected!
    """
    stmt = select(Assignment).where(Assignment.id == assignment_id)
    res = await db.execute(stmt)
    asgn = res.scalar_one_or_none()
    if not asgn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")

    if current_user.role != UserRole.MASTER.value and asgn.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    # Lease generation fencing check
    if asgn.generation != generation:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Stale lease generation {generation}. Current assignment generation is {asgn.generation}.",
        )

    item_stmt = select(AssignmentItem).where(
        AssignmentItem.id == item_id, AssignmentItem.assignment_id == assignment_id
    )
    item_res = await db.execute(item_stmt)
    item = item_res.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment item not found")

    item.disposition = req.disposition
    item.status = ItemStatus.LOCALLY_SAVED.value
    item.updated_at = datetime.now(timezone.utc)
    await db.flush()
    await db.refresh(item)

    return AssignmentItemResponse.model_validate(item)
