"""
Workflow service for Submissions, Validation, Staging, Publication, and Reviews.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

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
from app.models.users import AuditEvent, User, UserRole
from app.models.workflow import (
    AnnotationVersion,
    Review,
    ReviewDecision,
    Submission,
    SubmissionStatus,
    SyncJob,
    SyncJobStatus,
    SyncJobType,
)
from app.services import validator


async def submit_annotation(
    db: AsyncSession,
    assignment_id: int,
    item_id: int,
    generation: int,
    user: User,
    device_id: int | None,
    json_payload: str | None,
    disposition: str,
    idempotency_key: str | None = None,
) -> Submission:
    """
    Process an annotation submission for an assignment item with lease generation fencing.

    Guarantees:
    - Rejects stale lease generations with HTTP 409 Conflict.
    - Strictly validates JSON syntax, schema, coordinates, and disposition.
    - Missing JSON is rejected unless disposition is explicitly BACKGROUND_NEGATIVE.
    - Idempotent: duplicate submissions with the same idempotency_key return existing record.
    - Updates item and assignment status upon successful verification and publication.
    """
    # 1. Fetch assignment and verify ownership and lease generation
    stmt = (
        select(Assignment)
        .where(Assignment.id == assignment_id)
        .options(selectinload(Assignment.items))
    )
    res = await db.execute(stmt)
    asgn = res.scalar_one_or_none()
    if not asgn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")

    if user.role != UserRole.MASTER.value and asgn.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    # Critical lease generation fencing check
    if asgn.generation != generation:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Stale lease generation {generation}. Current assignment generation is {asgn.generation}. "
                "This work was reassigned or revoked and cannot overwrite current state."
            ),
        )

    # 2. Fetch item and image
    item_stmt = (
        select(AssignmentItem)
        .where(AssignmentItem.id == item_id, AssignmentItem.assignment_id == assignment_id)
        .options(selectinload(AssignmentItem.image))
    )
    item_res = await db.execute(item_stmt)
    item = item_res.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment item not found")

    image = item.image

    # 3. Check idempotency
    if not idempotency_key:
        idempotency_key = f"sub_{assignment_id}_{item_id}_gen{generation}_{uuid.uuid4().hex[:8]}"

    existing_sub_stmt = select(Submission).where(Submission.idempotency_key == idempotency_key)
    existing_sub_res = await db.execute(existing_sub_stmt)
    existing_sub = existing_sub_res.scalar_one_or_none()
    if existing_sub:
        return existing_sub

    # 4. Validate annotation payload
    val_result = validator.validate_annotation_payload(
        json_str=json_payload,
        disposition=disposition,
        expected_filename=image.filename,
        expected_width=image.width,
        expected_height=image.height,
    )

    # 5. Compute version number and checksum
    prev_ver_stmt = (
        select(func.coalesce(func.max(AnnotationVersion.version_num), 0))
        .where(AnnotationVersion.item_id == item.id)
    )
    prev_ver_res = await db.execute(prev_ver_stmt)
    next_ver_num = (prev_ver_res.scalar() or 0) + 1

    sha256 = (
        hashlib.sha256(json_payload.encode("utf-8")).hexdigest()
        if json_payload and json_payload.strip()
        else None
    )

    ver = AnnotationVersion(
        item_id=item.id,
        version_num=next_ver_num,
        file_size=len(json_payload.encode("utf-8")) if json_payload else 0,
        sha256=sha256,
        json_schema_valid=val_result.is_valid,
        bbox_valid=val_result.is_valid,
        validation_errors=json.dumps(val_result.errors) if val_result.errors else None,
        shapes_count=val_result.shapes_count,
        is_background_negative=val_result.is_background_negative,
        raw_json=json_payload,
        submitted_by=user.id,
        submitted_at=datetime.now(timezone.utc),
    )
    db.add(ver)
    await db.flush()

    # 6. Fetch dataset for path calculation
    ds_res = await db.execute(select(Dataset).where(Dataset.id == asgn.dataset_id))
    dataset = ds_res.scalar_one()

    # Calculate paths
    staging_path = f"{dataset.nas_path}/.staging/{idempotency_key}/{image.filename}.json"
    canonical_path = f"{dataset.nas_path}/{image.relative_path}.json"

    # 7. Create Submission record
    submission_status = (
        SubmissionStatus.PUBLISHED.value
        if val_result.is_valid
        else SubmissionStatus.FAILED.value
    )
    error_message = "; ".join(val_result.errors) if val_result.errors else None

    sub = Submission(
        idempotency_key=idempotency_key,
        assignment_id=asgn.id,
        item_id=item.id,
        annotation_version_id=ver.id,
        generation=generation,
        device_id=device_id,
        staging_path=staging_path,
        canonical_path=canonical_path,
        status=submission_status,
        checksum=sha256,
        error_message=error_message,
        published_at=datetime.now(timezone.utc) if val_result.is_valid else None,
    )
    db.add(sub)

    # 8. Update item status and disposition
    if val_result.is_valid:
        item.status = ItemStatus.PUBLISHED.value
        item.disposition = disposition
        image.status = "PUBLISHED"
    else:
        item.status = ItemStatus.NEEDS_CORRECTION.value

    item.updated_at = datetime.now(timezone.utc)
    await db.flush()

    # 9. Check if all items in assignment are published
    all_published = all(it.status == ItemStatus.PUBLISHED.value for it in asgn.items)
    if all_published:
        asgn.status = AssignmentStatus.PUBLISHED.value
        asgn.updated_at = datetime.now(timezone.utc)

        # Release active reservations upon full publication
        del_res_stmt = (
            select(ActiveImageReservation)
            .where(ActiveImageReservation.assignment_id == asgn.id)
        )
        res_to_del = (await db.execute(del_res_stmt)).scalars().all()
        for r in res_to_del:
            await db.delete(r)

    # 10. Audit event
    audit = AuditEvent(
        actor_user_id=user.id,
        actor_device_id=device_id,
        event_type="SUBMISSION_CREATED",
        target_type="SUBMISSION",
        target_id=sub.id,
        details={
            "item_id": item.id,
            "filename": image.filename,
            "status": submission_status,
            "disposition": disposition,
            "shapes_count": val_result.shapes_count,
            "idempotency_key": sub.idempotency_key,
        },
    )
    db.add(audit)
    await db.flush()
    await db.commit()
    await db.refresh(sub)
    return sub
