"""
Submission, validation, and review API endpoints.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.users import AuditEvent, User, UserRole
from app.models.workflow import Review, ReviewDecision, Submission, SubmissionStatus
from app.schemas.workflow import ReviewCreate, ReviewResponse, SubmissionCreate, SubmissionResponse
from app.security.dependencies import get_current_user
from app.services import workflow as workflow_service

router = APIRouter(prefix="/submissions", tags=["submissions"])


@router.post("", response_model=SubmissionResponse, status_code=status.HTTP_201_CREATED)
async def create_submission(
    req: SubmissionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SubmissionResponse:
    """
    Submit an image annotation or background negative declaration.
    Enforces lease generation fencing token.
    """
    sub = await workflow_service.submit_annotation(
        db=db,
        assignment_id=req.assignment_id,
        item_id=req.item_id,
        generation=req.generation,
        user=current_user,
        device_id=req.device_id,
        json_payload=req.json_payload,
        disposition=req.disposition,
        idempotency_key=req.idempotency_key,
    )
    return SubmissionResponse.model_validate(sub)


@router.get("/{submission_id}", response_model=SubmissionResponse)
async def get_submission(
    submission_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SubmissionResponse:
    """Get submission details."""
    stmt = select(Submission).where(Submission.id == submission_id)
    res = await db.execute(stmt)
    sub = res.scalar_one_or_none()
    if not sub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")
    return SubmissionResponse.model_validate(sub)


@router.post("/{submission_id}/review", response_model=ReviewResponse, status_code=status.HTTP_201_CREATED)
async def review_submission(
    submission_id: int,
    req: ReviewCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReviewResponse:
    """Submit quality review decision (Master or Reviewer only)."""
    if current_user.role not in (UserRole.MASTER.value, "REVIEWER"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Reviewer access required")

    sub_stmt = select(Submission).where(Submission.id == submission_id)
    sub_res = await db.execute(sub_stmt)
    sub = sub_res.scalar_one_or_none()
    if not sub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")

    review = Review(
        submission_id=sub.id,
        reviewer_id=current_user.id,
        decision=req.decision,
        reason=req.reason,
        created_at=datetime.now(timezone.utc),
    )
    db.add(review)

    audit = AuditEvent(
        actor_user_id=current_user.id,
        event_type="SUBMISSION_REVIEWED",
        target_type="SUBMISSION",
        target_id=sub.id,
        details={"decision": req.decision, "reason": req.reason},
    )
    db.add(audit)
    await db.commit()
    await db.refresh(review)
    return ReviewResponse.model_validate(review)
