"""
Pydantic schemas for Datasets, Catalog Revisions, Images, and Assignments.
"""
from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, Field, field_validator


# ── Dataset ───────────────────────────────────────────────────────────────────

class DatasetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=1024)
    nas_path: str = Field(min_length=1, max_length=512)


class DatasetResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    name: str
    description: str | None
    nas_path: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class DatasetListResponse(BaseModel):
    items: list[DatasetResponse]
    total: int


# ── Revision ──────────────────────────────────────────────────────────────────

class CatalogScanRequest(BaseModel):
    force_rescan: bool = False


class CatalogRevisionResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    dataset_id: int
    revision_number: int
    image_count: int
    scanned_at: datetime
    checksum: str | None


# ── Image ─────────────────────────────────────────────────────────────────────

class ImageResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    dataset_id: int
    catalog_position: int
    relative_path: str
    filename: str
    file_size: int
    width: int | None
    height: int | None
    sha256: str | None
    status: str
    first_seen_at: datetime


class ImageListResponse(BaseModel):
    items: list[ImageResponse]
    total: int
    page: int
    page_size: int


# ── Assignment ────────────────────────────────────────────────────────────────

class AssignmentCreateExactRange(BaseModel):
    dataset_id: int
    user_id: int
    start_pos: int = Field(ge=1, description="1-indexed start catalog position (inclusive)")
    end_pos: int = Field(ge=1, description="1-indexed end catalog position (inclusive)")

    @field_validator("end_pos")
    @classmethod
    def validate_range(cls, end_pos: int, info) -> int:
        start_pos = info.data.get("start_pos")
        if start_pos is not None and end_pos < start_pos:
            raise ValueError(f"end_pos ({end_pos}) must be >= start_pos ({start_pos})")
        return end_pos


class AssignmentCreateBatch(BaseModel):
    dataset_id: int
    user_id: int
    batch_size: int = Field(default=200, ge=1, le=2000)


class AssignmentItemResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    assignment_id: int
    image_id: int
    catalog_position: int
    status: str
    disposition: str
    created_at: datetime
    updated_at: datetime


class AssignmentResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    dataset_id: int
    revision_id: int
    user_id: int
    mode: str
    start_pos: int | None
    end_pos: int | None
    image_count: int
    status: str
    generation: int
    created_by_user_id: int
    created_at: datetime
    updated_at: datetime


class AssignmentDetailResponse(AssignmentResponse):
    items: list[AssignmentItemResponse]


class AssignmentManifestItem(BaseModel):
    image_id: int
    catalog_position: int
    relative_path: str
    filename: str
    file_size: int
    sha256: str | None
    item_status: str
    disposition: str


class AssignmentManifestResponse(BaseModel):
    assignment_id: int
    dataset_id: int
    dataset_name: str
    nas_root_path: str
    generation: int
    user_id: int
    status: str
    items: list[AssignmentManifestItem]


class ItemDispositionUpdate(BaseModel):
    disposition: str = Field(description="Explicit disposition: ANNOTATED, BACKGROUND_NEGATIVE, or NEEDS_CLARIFICATION")
    notes: str | None = None

    @field_validator("disposition")
    @classmethod
    def validate_disposition(cls, v: str) -> str:
        allowed = {"ANNOTATED", "BACKGROUND_NEGATIVE", "NEEDS_CLARIFICATION"}
        if v not in allowed:
            raise ValueError(f"disposition must be one of: {', '.join(sorted(allowed))}")
        return v
