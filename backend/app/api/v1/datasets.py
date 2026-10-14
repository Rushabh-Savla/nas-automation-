"""
Dataset and catalog endpoints.
"""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.catalog import Dataset, DatasetRevision, Image
from app.models.users import User
from app.schemas.catalog import (
    CatalogRevisionResponse,
    DatasetCreate,
    DatasetListResponse,
    DatasetResponse,
    ImageListResponse,
    ImageResponse,
)
from app.security.dependencies import get_current_user, require_master
from app.services import catalog as catalog_service

router = APIRouter(prefix="/datasets", tags=["datasets"])


@router.get("", response_model=DatasetListResponse)
async def list_datasets(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DatasetListResponse:
    """List all registered datasets."""
    stmt = select(Dataset).order_by(Dataset.id.asc())
    res = await db.execute(stmt)
    items = list(res.scalars().all())
    return DatasetListResponse(
        items=[DatasetResponse.model_validate(d) for d in items],
        total=len(items),
    )


@router.post("", response_model=DatasetResponse, status_code=status.HTTP_201_CREATED)
async def create_dataset(
    data: DatasetCreate,
    current_user: User = Depends(require_master),
    db: AsyncSession = Depends(get_db),
) -> DatasetResponse:
    """Register a new dataset (Master only)."""
    dataset = await catalog_service.create_dataset(
        db=db,
        data=data,
        actor_user_id=current_user.id,
    )
    return DatasetResponse.model_validate(dataset)


@router.get("/{dataset_id}", response_model=DatasetResponse)
async def get_dataset(
    dataset_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DatasetResponse:
    res = await db.execute(select(Dataset).where(Dataset.id == dataset_id))
    ds = res.scalar_one_or_none()
    if not ds:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    return DatasetResponse.model_validate(ds)


@router.post("/{dataset_id}/scan", response_model=CatalogRevisionResponse)
async def scan_catalog(
    dataset_id: int,
    discovered_files: list[dict[str, Any]],
    current_user: User = Depends(require_master),
    db: AsyncSession = Depends(get_db),
) -> CatalogRevisionResponse:
    """
    Publish a catalog scan result and generate a new immutable revision. (Master only)
    """
    revision = await catalog_service.scan_and_update_catalog(
        db=db,
        dataset_id=dataset_id,
        discovered_files=discovered_files,
        actor_user_id=current_user.id,
    )
    return CatalogRevisionResponse.model_validate(revision)


@router.get("/{dataset_id}/images", response_model=ImageListResponse)
async def list_images(
    dataset_id: int,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    status: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ImageListResponse:
    """Query catalog images with pagination and status filtering."""
    stmt = select(Image).where(Image.dataset_id == dataset_id)
    count_stmt = select(func.count(Image.id)).where(Image.dataset_id == dataset_id)

    if status:
        stmt = stmt.where(Image.status == status)
        count_stmt = count_stmt.where(Image.status == status)

    total_res = await db.execute(count_stmt)
    total = total_res.scalar_one()

    offset = (page - 1) * page_size
    stmt = stmt.order_by(Image.catalog_position.asc()).offset(offset).limit(page_size)
    items_res = await db.execute(stmt)
    items = list(items_res.scalars().all())

    return ImageListResponse(
        items=[ImageResponse.model_validate(img) for img in items],
        total=total,
        page=page,
        page_size=page_size,
    )
