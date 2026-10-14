"""
SQLAlchemy models for Workflow: Annotation Versions, Submissions, Sync Jobs, and Reviews.
"""
from __future__ import annotations

import enum
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.users import FK_BIGINT, PK_BIGINT


class SubmissionStatus(str, enum.Enum):
    PENDING = "PENDING"
    UPLOADING = "UPLOADING"
    UPLOADED = "UPLOADED"
    VERIFYING = "VERIFYING"
    VERIFIED = "VERIFIED"
    PUBLISHING = "PUBLISHING"
    PUBLISHED = "PUBLISHED"
    FAILED = "FAILED"
    STALE = "STALE"
    CONFLICT = "CONFLICT"


class SyncJobType(str, enum.Enum):
    UPLOAD = "UPLOAD"
    DOWNLOAD = "DOWNLOAD"
    CATALOG_SCAN = "CATALOG_SCAN"
    CLEANUP = "CLEANUP"


class SyncJobStatus(str, enum.Enum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ReviewDecision(str, enum.Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CORRECTION_REQUESTED = "CORRECTION_REQUESTED"


class AnnotationVersion(Base):
    """
    Stores an immutable snapshot of an annotation parsed from X-AnyLabeling JSON.
    """
    __tablename__ = "annotation_versions"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    item_id: Mapped[int] = mapped_column(
        FK_BIGINT, ForeignKey("assignment_items.id", ondelete="CASCADE"), nullable=False
    )
    version_num: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    file_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    
    # Validation outcomes
    json_schema_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    bbox_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    validation_errors: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON-encoded error list

    # Content summary
    shapes_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_background_negative: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    raw_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # Snapshot of annotation JSON payload

    submitted_by: Mapped[int | None] = mapped_column(FK_BIGINT, ForeignKey("users.id"), nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    item: Mapped["AssignmentItem"] = relationship("AssignmentItem")

    __table_args__ = (
        UniqueConstraint("item_id", "version_num", name="uq_annotation_version"),
        Index("idx_annotations_item", "item_id"),
    )


class Submission(Base):
    """
    Durable submission record for transferring, staging, and publishing an annotated item.
    """
    __tablename__ = "submissions"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    assignment_id: Mapped[int] = mapped_column(
        FK_BIGINT, ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[int] = mapped_column(
        FK_BIGINT, ForeignKey("assignment_items.id", ondelete="CASCADE"), nullable=False
    )
    annotation_version_id: Mapped[int | None] = mapped_column(
        FK_BIGINT, ForeignKey("annotation_versions.id"), nullable=True
    )
    generation: Mapped[int] = mapped_column(BigInteger, nullable=False)
    device_id: Mapped[int | None] = mapped_column(FK_BIGINT, ForeignKey("devices.id"), nullable=True)

    staging_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    canonical_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SubmissionStatus.PENDING.value
    )
    checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    assignment: Mapped["Assignment"] = relationship("Assignment")
    item: Mapped["AssignmentItem"] = relationship("AssignmentItem")
    annotation_version: Mapped["AnnotationVersion | None"] = relationship("AnnotationVersion")
    reviews: Mapped[list["Review"]] = relationship("Review", back_populates="submission")

    __table_args__ = (
        Index("idx_submissions_item", "item_id"),
        Index("idx_submissions_assignment", "assignment_id"),
        Index("idx_submissions_status", "status"),
    )


class SyncJob(Base):
    """
    Durable PostgreSQL-backed queue for asynchronous synchronization tasks.
    """
    __tablename__ = "sync_jobs"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    job_type: Mapped[str] = mapped_column(String(32), nullable=False)
    submission_id: Mapped[int | None] = mapped_column(
        FK_BIGINT, ForeignKey("submissions.id", ondelete="CASCADE"), nullable=True
    )
    assignment_id: Mapped[int | None] = mapped_column(
        FK_BIGINT, ForeignKey("assignments.id", ondelete="CASCADE"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SyncJobStatus.QUEUED.value
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    worker_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("idx_sync_jobs_status_priority", "status", "priority"),
    )


class Review(Base):
    """
    Optional quality review decision by Master or Reviewer.
    """
    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    submission_id: Mapped[int] = mapped_column(
        FK_BIGINT, ForeignKey("submissions.id", ondelete="CASCADE"), nullable=False
    )
    reviewer_id: Mapped[int] = mapped_column(FK_BIGINT, ForeignKey("users.id"), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    submission: Mapped["Submission"] = relationship("Submission", back_populates="reviews")
    reviewer: Mapped["User"] = relationship("User")

    __table_args__ = (
        Index("idx_reviews_submission", "submission_id"),
    )
