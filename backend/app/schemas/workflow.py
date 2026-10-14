"""
Pydantic schemas for Workflow Submissions, Reviews, and Sync Jobs.
"""
from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class SubmissionCreate(BaseModel):
    assignment_id: int
    item_id: int
    generation: int = Field(..., description="Lease generation token for fencing")
    device_id: int | None = None
    disposition: str = Field(default="ANNOTATED", description="ANNOTATED, BACKGROUND_NEGATIVE, or NEEDS_CLARIFICATION")
    json_payload: str | None = Field(default=None, description="X-AnyLabeling JSON string")
    idempotency_key: str | None = None


class SubmissionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    idempotency_key: str
    assignment_id: int
    item_id: int
    annotation_version_id: int | None
    generation: int
    status: str
    staging_path: str | None
    canonical_path: str | None
    checksum: str | None
    error_message: str | None
    created_at: datetime
    published_at: datetime | None


class ReviewCreate(BaseModel):
    decision: str = Field(..., description="APPROVED, REJECTED, or CORRECTION_REQUESTED")
    reason: str | None = None


class ReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    submission_id: int
    reviewer_id: int
    decision: str
    reason: str | None
    created_at: datetime
