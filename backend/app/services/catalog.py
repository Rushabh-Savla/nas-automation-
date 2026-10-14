"""
Catalog and Assignment coordination service.
Implements exact range assignment, automatic batch allocation,
database-enforced atomic reservations, ownership fencing, and conflict reporting.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.models.catalog import (
    ActiveImageReservation,
    Assignment,
    AssignmentItem,
    AssignmentMode,
    AssignmentStatus,
    Dataset,
    DatasetRevision,
    Image,
    ImageStatus,
    ItemDisposition,
    ItemStatus,
)
from app.models.users import User
from app.schemas.catalog import (
    AssignmentCreateBatch,
    AssignmentCreateExactRange,
    DatasetCreate,
)
from app.services.auth import _record_audit

log = get_logger(__name__)


def _natural_sort_key(s: str) -> list[Any]:
    """Sort strings containing numbers in human natural order."""
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r"(\d+)", s)]


# ── Dataset management ────────────────────────────────────────────────────────

async def create_dataset(
    db: AsyncSession,
    data: DatasetCreate,
    actor_user_id: int,
) -> Dataset:
    dataset = Dataset(
        name=data.name,
        description=data.description,
        nas_path=data.nas_path,
        is_active=True,
    )
    db.add(dataset)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Dataset with name '{data.name}' already exists",
        )

    await _record_audit(
        db,
        actor_user_id=actor_user_id,
        event_type="DATASET_CREATED",
        target_type="dataset",
        target_id=dataset.id,
        details={"name": dataset.name, "nas_path": dataset.nas_path},
    )
    log.info("dataset_created", dataset_id=dataset.id, name=dataset.name)
    return dataset


# ── Catalog Scanning and Versioning ───────────────────────────────────────────

async def scan_and_update_catalog(
    db: AsyncSession,
    dataset_id: int,
    discovered_files: list[dict[str, Any]],
    actor_user_id: int | None = None,
) -> DatasetRevision:
    """
    Update catalog with discovered images deterministically.
    Preserves catalog positions for existing images.
    Appends newly discovered images in natural sort order.
    Creates a new immutable DatasetRevision.
    """
    ds_res = await db.execute(select(Dataset).where(Dataset.id == dataset_id))
    dataset = ds_res.scalar_one_or_none()
    if not dataset:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    # Get latest revision number
    rev_res = await db.execute(
        select(func.max(DatasetRevision.revision_number)).where(
            DatasetRevision.dataset_id == dataset_id
        )
    )
    max_rev = rev_res.scalar_one_or_none() or 0
    new_rev_number = max_rev + 1

    # Get existing images mapped by relative_path
    existing_res = await db.execute(
        select(Image).where(Image.dataset_id == dataset_id).order_by(Image.catalog_position.asc())
    )
    existing_images = list(existing_res.scalars().all())
    existing_map = {img.relative_path: img for img in existing_images}
    max_pos = max((img.catalog_position for img in existing_images), default=0)

    # Sort discovered files deterministically
    sorted_files = sorted(discovered_files, key=lambda f: _natural_sort_key(f["relative_path"]))

    new_images_added = 0
    for file_info in sorted_files:
        rel_path = file_info["relative_path"]
        if rel_path in existing_map:
            # Update metadata if needed without changing position
            img = existing_map[rel_path]
            img.file_size = file_info.get("file_size", img.file_size)
            if file_info.get("sha256"):
                img.sha256 = file_info["sha256"]
            if file_info.get("source_mtime"):
                img.source_mtime = file_info["source_mtime"]
        else:
            max_pos += 1
            new_img = Image(
                dataset_id=dataset_id,
                catalog_position=max_pos,
                relative_path=rel_path,
                filename=file_info["filename"],
                file_size=file_info.get("file_size", 0),
                width=file_info.get("width"),
                height=file_info.get("height"),
                sha256=file_info.get("sha256"),
                source_mtime=file_info.get("source_mtime"),
                status=ImageStatus.UNASSIGNED.value,
            )
            db.add(new_img)
            new_images_added += 1

    total_images = len(existing_images) + new_images_added

    revision = DatasetRevision(
        dataset_id=dataset_id,
        revision_number=new_rev_number,
        image_count=total_images,
    )
    db.add(revision)
    await db.flush()

    await _record_audit(
        db,
        actor_user_id=actor_user_id,
        event_type="CATALOG_REVISION_CREATED",
        target_type="dataset_revision",
        target_id=revision.id,
        details={
            "dataset_id": dataset_id,
            "revision_number": new_rev_number,
            "total_images": total_images,
            "new_images": new_images_added,
        },
    )
    log.info(
        "catalog_scanned",
        dataset_id=dataset_id,
        revision=new_rev_number,
        total=total_images,
        added=new_images_added,
    )
    return revision


# ── Assignment Engine: Mode A (Exact Range) ───────────────────────────────────

async def assign_exact_range(
    db: AsyncSession,
    req: AssignmentCreateExactRange,
    created_by_user_id: int,
) -> Assignment:
    """
    Mode A: Assign an exact inclusive image range [start_pos, end_pos].
    Enforces atomic active ownership reservations.
    Rejects immediately on any conflict.
    """
    # 1. Validate user
    user_res = await db.execute(select(User).where(User.id == req.user_id))
    user = user_res.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot assign work to disabled user")

    # 2. Get latest revision
    rev_res = await db.execute(
        select(DatasetRevision)
        .where(DatasetRevision.dataset_id == req.dataset_id)
        .order_by(DatasetRevision.revision_number.desc())
        .limit(1)
    )
    revision = rev_res.scalar_one_or_none()
    if not revision:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dataset has no catalog revisions. Scan catalog first.",
        )

    # 3. Query all requested images
    expected_count = req.end_pos - req.start_pos + 1
    images_res = await db.execute(
        select(Image)
        .where(
            Image.dataset_id == req.dataset_id,
            Image.catalog_position >= req.start_pos,
            Image.catalog_position <= req.end_pos,
        )
        .order_by(Image.catalog_position.asc())
    )
    images = list(images_res.scalars().all())

    if len(images) != expected_count:
        missing_count = expected_count - len(images)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Requested range [{req.start_pos}..{req.end_pos}] exceeds catalog. Missing {missing_count} images.",
        )

    image_ids = [img.id for img in images]

    # 4. Check for existing active reservations
    conflicts_res = await db.execute(
        select(ActiveImageReservation).where(ActiveImageReservation.image_id.in_(image_ids))
    )
    conflicts = list(conflicts_res.scalars().all())
    if conflicts:
        conflict_ids = [c.image_id for c in conflicts]
        conflict_images = [img.filename for img in images if img.id in conflict_ids]
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": f"{len(conflicts)} images in requested range are already actively assigned",
                "conflicting_image_ids": conflict_ids,
                "conflicting_filenames": conflict_images[:10],
            },
        )

    # 5. Create Assignment record
    assignment = Assignment(
        dataset_id=req.dataset_id,
        revision_id=revision.id,
        user_id=req.user_id,
        mode=AssignmentMode.EXACT_RANGE.value,
        start_pos=req.start_pos,
        end_pos=req.end_pos,
        image_count=expected_count,
        status=AssignmentStatus.ACTIVE.value,
        generation=1,
        created_by_user_id=created_by_user_id,
    )
    db.add(assignment)
    await db.flush()

    # 6. Reserve images and create items
    for img in images:
        reservation = ActiveImageReservation(
            image_id=img.id,
            assignment_id=assignment.id,
            user_id=req.user_id,
        )
        db.add(reservation)

        item = AssignmentItem(
            assignment_id=assignment.id,
            image_id=img.id,
            catalog_position=img.catalog_position,
            status=ItemStatus.ASSIGNED.value,
            disposition=ItemDisposition.UNSPECIFIED.value,
        )
        db.add(item)
        img.status = ImageStatus.ASSIGNED.value

    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Concurrent conflict: one or more images were just reserved by another request.",
        )

    await _record_audit(
        db,
        actor_user_id=created_by_user_id,
        event_type="ASSIGNMENT_CREATED",
        target_type="assignment",
        target_id=assignment.id,
        details={
            "mode": "EXACT_RANGE",
            "start_pos": req.start_pos,
            "end_pos": req.end_pos,
            "image_count": expected_count,
            "assigned_to_user_id": req.user_id,
        },
    )
    log.info(
        "exact_range_assigned",
        assignment_id=assignment.id,
        user_id=req.user_id,
        start_pos=req.start_pos,
        end_pos=req.end_pos,
    )
    return assignment


# ── Assignment Engine: Mode B (Automatic Batch) ───────────────────────────────

async def assign_batch(
    db: AsyncSession,
    req: AssignmentCreateBatch,
    created_by_user_id: int,
) -> Assignment:
    """
    Mode B: Allocate next available unassigned images in catalog order.
    Uses concurrency-safe locking and atomic reservations.
    """
    # 1. Validate user
    user_res = await db.execute(select(User).where(User.id == req.user_id))
    user = user_res.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or disabled user")

    # 2. Get latest revision
    rev_res = await db.execute(
        select(DatasetRevision)
        .where(DatasetRevision.dataset_id == req.dataset_id)
        .order_by(DatasetRevision.revision_number.desc())
        .limit(1)
    )
    revision = rev_res.scalar_one_or_none()
    if not revision:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Dataset has no catalog revisions")

    # 3. Select next eligible unassigned images
    # We query images that are UNASSIGNED and NOT in active_image_reservations
    subq = select(ActiveImageReservation.image_id)
    stmt = (
        select(Image)
        .where(
            Image.dataset_id == req.dataset_id,
            Image.status == ImageStatus.UNASSIGNED.value,
            ~Image.id.in_(subq),
        )
        .order_by(Image.catalog_position.asc())
        .limit(req.batch_size)
    )

    # In PostgreSQL, with_for_update(skip_locked=True) prevents race conditions
    if db.bind and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)

    images_res = await db.execute(stmt)
    images = list(images_res.scalars().all())

    if not images:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No eligible unassigned images available in dataset",
        )

    # 4. Create Assignment record
    start_pos = images[0].catalog_position
    end_pos = images[-1].catalog_position
    count = len(images)

    assignment = Assignment(
        dataset_id=req.dataset_id,
        revision_id=revision.id,
        user_id=req.user_id,
        mode=AssignmentMode.BATCH_SIZE.value,
        start_pos=start_pos,
        end_pos=end_pos,
        image_count=count,
        status=AssignmentStatus.ACTIVE.value,
        generation=1,
        created_by_user_id=created_by_user_id,
    )
    db.add(assignment)
    await db.flush()

    # 5. Atomically reserve
    for img in images:
        reservation = ActiveImageReservation(
            image_id=img.id,
            assignment_id=assignment.id,
            user_id=req.user_id,
        )
        db.add(reservation)

        item = AssignmentItem(
            assignment_id=assignment.id,
            image_id=img.id,
            catalog_position=img.catalog_position,
            status=ItemStatus.ASSIGNED.value,
            disposition=ItemDisposition.UNSPECIFIED.value,
        )
        db.add(item)
        img.status = ImageStatus.ASSIGNED.value

    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Concurrent allocation conflict. Please retry.",
        )

    await _record_audit(
        db,
        actor_user_id=created_by_user_id,
        event_type="ASSIGNMENT_CREATED",
        target_type="assignment",
        target_id=assignment.id,
        details={
            "mode": "BATCH_SIZE",
            "batch_size": req.batch_size,
            "allocated_count": count,
            "assigned_to_user_id": req.user_id,
        },
    )
    return assignment


# ── Assignment Lifecycle & Reassignment ───────────────────────────────────────

async def cancel_assignment(
    db: AsyncSession,
    assignment_id: int,
    actor_user_id: int,
) -> Assignment:
    """
    Cancel an assignment, release its active reservations, and bump generation (fences agent).
    """
    res = await db.execute(select(Assignment).where(Assignment.id == assignment_id))
    assignment = res.scalar_one_or_none()
    if not assignment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")

    # Release reservations
    from sqlalchemy import delete
    await db.execute(
        delete(ActiveImageReservation).where(ActiveImageReservation.assignment_id == assignment_id)
    )

    # Return unfinished images to UNASSIGNED
    items_res = await db.execute(
        select(AssignmentItem).where(
            AssignmentItem.assignment_id == assignment_id,
            AssignmentItem.status != ItemStatus.PUBLISHED.value,
        )
    )
    unfinished_items = list(items_res.scalars().all())
    unfinished_ids = [it.image_id for it in unfinished_items]
    if unfinished_ids:
        await db.execute(
            update(Image)
            .where(Image.id.in_(unfinished_ids))
            .values(status=ImageStatus.UNASSIGNED.value)
        )

    assignment.status = AssignmentStatus.CANCELLED.value
    assignment.generation += 1  # Bump fencing token so old agent is rejected

    await _record_audit(
        db,
        actor_user_id=actor_user_id,
        event_type="ASSIGNMENT_CANCELLED",
        target_type="assignment",
        target_id=assignment_id,
        details={"released_images": len(unfinished_ids)},
    )
    log.info("assignment_cancelled", assignment_id=assignment_id, actor=actor_user_id)
    return assignment


async def reassign_assignment(
    db: AsyncSession,
    assignment_id: int,
    new_user_id: int,
    actor_user_id: int,
) -> Assignment:
    """
    Safely reassign work to another user.
    Fences the previous agent by bumping the assignment generation token.
    Updates active reservations to the new user.
    """
    user_res = await db.execute(select(User).where(User.id == new_user_id))
    new_user = user_res.scalar_one_or_none()
    if not new_user or not new_user.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or disabled target user")

    asgn_res = await db.execute(select(Assignment).where(Assignment.id == assignment_id))
    assignment = asgn_res.scalar_one_or_none()
    if not assignment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")

    old_user_id = assignment.user_id
    assignment.user_id = new_user_id
    assignment.generation += 1  # Fence previous session
    assignment.status = AssignmentStatus.ACTIVE.value

    # Update active reservations
    await db.execute(
        update(ActiveImageReservation)
        .where(ActiveImageReservation.assignment_id == assignment_id)
        .values(user_id=new_user_id)
    )

    await _record_audit(
        db,
        actor_user_id=actor_user_id,
        event_type="ASSIGNMENT_REASSIGNED",
        target_type="assignment",
        target_id=assignment_id,
        details={
            "old_user_id": old_user_id,
            "new_user_id": new_user_id,
            "generation": assignment.generation,
        },
    )
    log.info(
        "assignment_reassigned",
        assignment_id=assignment_id,
        old_user=old_user_id,
        new_user=new_user_id,
        generation=assignment.generation,
    )
    return assignment
