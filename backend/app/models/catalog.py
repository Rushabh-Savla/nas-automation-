"""
SQLAlchemy ORM models for Datasets, Revisions, Images, Assignments, and Atomic Reservations.
"""
from __future__ import annotations

import enum
from datetime import datetime, timezone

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
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.users import FK_BIGINT, PK_BIGINT


class ImageStatus(str, enum.Enum):
    UNASSIGNED = "UNASSIGNED"
    ASSIGNED = "ASSIGNED"
    PUBLISHED = "PUBLISHED"


class AssignmentMode(str, enum.Enum):
    EXACT_RANGE = "EXACT_RANGE"
    BATCH_SIZE = "BATCH_SIZE"


class AssignmentStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    SUBMITTED = "SUBMITTED"
    VALIDATING = "VALIDATING"
    PUBLISHED = "PUBLISHED"
    PAUSED = "PAUSED"
    CANCELLED = "CANCELLED"
    REASSIGNED = "REASSIGNED"


class ItemStatus(str, enum.Enum):
    ASSIGNED = "ASSIGNED"
    IN_PROGRESS = "IN_PROGRESS"
    LOCALLY_SAVED = "LOCALLY_SAVED"
    SUBMITTED = "SUBMITTED"
    VALIDATING = "VALIDATING"
    PUBLISHED = "PUBLISHED"
    NEEDS_CORRECTION = "NEEDS_CORRECTION"
    CONFLICT = "CONFLICT"


class ItemDisposition(str, enum.Enum):
    UNSPECIFIED = "UNSPECIFIED"
    ANNOTATED = "ANNOTATED"
    BACKGROUND_NEGATIVE = "BACKGROUND_NEGATIVE"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"


class Dataset(Base):
    __tablename__ = "datasets"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    nas_path: Mapped[str] = mapped_column(String(512), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    revisions: Mapped[list["DatasetRevision"]] = relationship(
        "DatasetRevision", back_populates="dataset", cascade="all, delete-orphan"
    )
    images: Mapped[list["Image"]] = relationship("Image", back_populates="dataset")


class DatasetRevision(Base):
    __tablename__ = "dataset_revisions"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    dataset_id: Mapped[int] = mapped_column(
        FK_BIGINT, ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    image_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    scanned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)

    dataset: Mapped["Dataset"] = relationship("Dataset", back_populates="revisions")

    __table_args__ = (
        UniqueConstraint("dataset_id", "revision_number", name="uq_dataset_revision"),
    )


class Image(Base):
    __tablename__ = "images"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    dataset_id: Mapped[int] = mapped_column(
        FK_BIGINT, ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    catalog_position: Mapped[int] = mapped_column(Integer, nullable=False)
    relative_path: Mapped[str] = mapped_column(String(512), nullable=False)
    filename: Mapped[str] = mapped_column(String(256), nullable=False)
    file_size: Mapped[int] = mapped_column(PK_BIGINT, nullable=False)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_mtime: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ImageStatus.UNASSIGNED.value
    )
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    dataset: Mapped["Dataset"] = relationship("Dataset", back_populates="images")
    active_reservation: Mapped["ActiveImageReservation | None"] = relationship(
        "ActiveImageReservation", back_populates="image", uselist=False
    )

    __table_args__ = (
        UniqueConstraint("dataset_id", "catalog_position", name="uq_image_dataset_position"),
        UniqueConstraint("dataset_id", "relative_path", name="uq_image_dataset_path"),
        Index("idx_images_dataset_status", "dataset_id", "status"),
        Index("idx_images_catalog_pos", "dataset_id", "catalog_position"),
    )


class Assignment(Base):
    __tablename__ = "assignments"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    dataset_id: Mapped[int] = mapped_column(
        FK_BIGINT, ForeignKey("datasets.id"), nullable=False
    )
    revision_id: Mapped[int] = mapped_column(
        FK_BIGINT, ForeignKey("dataset_revisions.id"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        FK_BIGINT, ForeignKey("users.id"), nullable=False
    )
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    start_pos: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_pos: Mapped[int | None] = mapped_column(Integer, nullable=True)
    image_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=AssignmentStatus.ACTIVE.value
    )
    generation: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by_user_id: Mapped[int] = mapped_column(
        FK_BIGINT, ForeignKey("users.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    items: Mapped[list["AssignmentItem"]] = relationship(
        "AssignmentItem", back_populates="assignment", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("idx_assignments_user_status", "user_id", "status"),
        Index("idx_assignments_dataset_status", "dataset_id", "status"),
    )


class AssignmentItem(Base):
    __tablename__ = "assignment_items"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    assignment_id: Mapped[int] = mapped_column(
        FK_BIGINT, ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False
    )
    image_id: Mapped[int] = mapped_column(
        FK_BIGINT, ForeignKey("images.id"), nullable=False
    )
    catalog_position: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ItemStatus.ASSIGNED.value
    )
    disposition: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ItemDisposition.UNSPECIFIED.value
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    assignment: Mapped["Assignment"] = relationship("Assignment", back_populates="items")
    image: Mapped["Image"] = relationship("Image")

    __table_args__ = (
        UniqueConstraint("assignment_id", "image_id", name="uq_assignment_item"),
        Index("idx_items_status", "status"),
        Index("idx_items_image", "image_id"),
    )


class ActiveImageReservation(Base):
    """
    Database-enforced active ownership exclusivity.
    image_id is the primary key: at most ONE active reservation can exist per image across the entire system.
    """
    __tablename__ = "active_image_reservations"

    image_id: Mapped[int] = mapped_column(
        PK_BIGINT, ForeignKey("images.id", ondelete="CASCADE"), primary_key=True
    )
    assignment_id: Mapped[int] = mapped_column(
        FK_BIGINT, ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        FK_BIGINT, ForeignKey("users.id"), nullable=False
    )
    reserved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    image: Mapped["Image"] = relationship("Image", back_populates="active_reservation")

    __table_args__ = (
        Index("idx_active_reservations_user", "user_id"),
        Index("idx_active_reservations_assignment", "assignment_id"),
    )
