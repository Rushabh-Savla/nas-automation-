"""
Tests for Workflow Submissions, Validation, Stale Lease Fencing, and Negative Dispositions.
"""
from __future__ import annotations

import json
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.catalog import AssignmentStatus, ItemDisposition, ItemStatus
from app.services import catalog as catalog_service
from app.schemas.catalog import AssignmentCreateExactRange, DatasetCreate


import pytest_asyncio

import uuid

@pytest_asyncio.fixture
async def setup_assignment_fixture(db_session: AsyncSession, admin_user, annotator_user):
    """Set up dataset with 2 images and assign image 1-2 to annotator_user."""
    ds_name = f"workflow_test_ds_{uuid.uuid4().hex[:8]}"
    ds = await catalog_service.create_dataset(
        db=db_session,
        data=DatasetCreate(name=ds_name, nas_path="/nas/data/workflow_ds"),
        actor_user_id=admin_user.id,
    )
    rev = await catalog_service.scan_and_update_catalog(
        db=db_session,
        dataset_id=ds.id,
        discovered_files=[
            {
                "relative_path": "img_001.jpg",
                "filename": "img_001.jpg",
                "file_size": 1024,
                "width": 800,
                "height": 600,
            },
            {
                "relative_path": "img_002.jpg",
                "filename": "img_002.jpg",
                "file_size": 2048,
                "width": 800,
                "height": 600,
            },
        ],
        actor_user_id=admin_user.id,
    )
    asgn = await catalog_service.assign_exact_range(
        db=db_session,
        req=AssignmentCreateExactRange(
            dataset_id=ds.id,
            user_id=annotator_user.id,
            start_pos=1,
            end_pos=2,
        ),
        created_by_user_id=admin_user.id,
    )
    from sqlalchemy.orm import selectinload
    stmt = (
        select(catalog_service.Assignment)
        .where(catalog_service.Assignment.id == asgn.id)
        .options(selectinload(catalog_service.Assignment.items))
    )
    res = await db_session.execute(stmt)
    asgn_with_items = res.scalar_one()
    return ds, rev, asgn_with_items


@pytest.mark.asyncio
async def test_get_my_active_assignment(
    client: AsyncClient,
    annotator_headers: dict[str, str],
    setup_assignment_fixture,
):
    """Annotator can retrieve their active assignment manifest via /assignments/my/active."""
    _, _, asgn = setup_assignment_fixture

    resp = await client.get("/api/v1/assignments/my/active", headers=annotator_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["assignment_id"] == asgn.id
    assert data["generation"] == 1
    assert len(data["items"]) == 2


@pytest.mark.asyncio
async def test_submit_valid_annotated_json(
    client: AsyncClient,
    annotator_headers: dict[str, str],
    setup_assignment_fixture,
):
    """Submitting valid X-AnyLabeling JSON publishes the item."""
    _, _, asgn = setup_assignment_fixture
    item_id = asgn.items[0].id

    valid_json = {
        "version": "2.4.0",
        "flags": {},
        "shapes": [
            {
                "label": "car",
                "points": [[50.0, 50.0], [200.0, 200.0]],
                "group_id": None,
                "shape_type": "rectangle",
                "flags": {},
            }
        ],
        "imagePath": "img_001.jpg",
        "imageData": None,
        "imageHeight": 600,
        "imageWidth": 800,
    }

    sub_req = {
        "assignment_id": asgn.id,
        "item_id": item_id,
        "generation": asgn.generation,
        "disposition": "ANNOTATED",
        "json_payload": json.dumps(valid_json),
    }

    resp = await client.post("/api/v1/submissions", json=sub_req, headers=annotator_headers)
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "PUBLISHED"
    assert data["annotation_version_id"] is not None
    assert data["canonical_path"].endswith("img_001.jpg.json")
    assert data["published_at"] is not None


@pytest.mark.asyncio
async def test_submit_stale_lease_generation_rejected(
    client: AsyncClient,
    annotator_headers: dict[str, str],
    setup_assignment_fixture,
):
    """Stale lease generation is rejected with HTTP 409 Conflict (fencing protection)."""
    _, _, asgn = setup_assignment_fixture
    item_id = asgn.items[0].id

    sub_req = {
        "assignment_id": asgn.id,
        "item_id": item_id,
        "generation": 999,  # Obsolete generation token
        "disposition": "ANNOTATED",
        "json_payload": json.dumps({"shapes": []}),
    }

    resp = await client.post("/api/v1/submissions", json=sub_req, headers=annotator_headers)
    assert resp.status_code == 409
    assert "Stale lease generation" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_submit_missing_json_not_treated_as_negative(
    client: AsyncClient,
    annotator_headers: dict[str, str],
    setup_assignment_fixture,
):
    """Missing JSON is not silently assumed to be background negative."""
    _, _, asgn = setup_assignment_fixture
    item_id = asgn.items[0].id

    sub_req = {
        "assignment_id": asgn.id,
        "item_id": item_id,
        "generation": asgn.generation,
        "disposition": "ANNOTATED",
        "json_payload": None,  # No JSON provided
    }

    resp = await client.post("/api/v1/submissions", json=sub_req, headers=annotator_headers)
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "FAILED"
    assert "cannot be treated as a background negative" in data["error_message"]


@pytest.mark.asyncio
async def test_submit_explicit_background_negative(
    client: AsyncClient,
    annotator_headers: dict[str, str],
    setup_assignment_fixture,
):
    """Annotator explicitly declaring BACKGROUND_NEGATIVE succeeds with 0 shapes."""
    _, _, asgn = setup_assignment_fixture
    item_id = asgn.items[0].id

    sub_req = {
        "assignment_id": asgn.id,
        "item_id": item_id,
        "generation": asgn.generation,
        "disposition": "BACKGROUND_NEGATIVE",
        "json_payload": None,
    }

    resp = await client.post("/api/v1/submissions", json=sub_req, headers=annotator_headers)
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "PUBLISHED"
    assert data["error_message"] is None


@pytest.mark.asyncio
async def test_submit_nan_coordinates_rejected(
    client: AsyncClient,
    annotator_headers: dict[str, str],
    setup_assignment_fixture,
):
    """Shapes with non-numeric or invalid coordinates fail validation."""
    _, _, asgn = setup_assignment_fixture
    item_id = asgn.items[0].id

    invalid_json = {
        "shapes": [
            {
                "label": "pedestrian",
                "points": [[-10.0, 50.0], [200.0, 200.0]],  # negative coordinate
                "shape_type": "rectangle",
            }
        ]
    }

    sub_req = {
        "assignment_id": asgn.id,
        "item_id": item_id,
        "generation": asgn.generation,
        "disposition": "ANNOTATED",
        "json_payload": json.dumps(invalid_json),
    }

    resp = await client.post("/api/v1/submissions", json=sub_req, headers=annotator_headers)
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "FAILED"
    assert "negative coordinate" in data["error_message"]


@pytest.mark.asyncio
async def test_all_items_published_marks_assignment_published(
    client: AsyncClient,
    annotator_headers: dict[str, str],
    setup_assignment_fixture,
):
    """When both items in the assignment are published, assignment status transitions to PUBLISHED."""
    _, _, asgn = setup_assignment_fixture

    for item in asgn.items:
        resp = await client.post(
            "/api/v1/submissions",
            json={
                "assignment_id": asgn.id,
                "item_id": item.id,
                "generation": asgn.generation,
                "disposition": "BACKGROUND_NEGATIVE",
                "json_payload": None,
            },
            headers=annotator_headers,
        )
        assert resp.status_code == 201
        assert resp.json()["status"] == "PUBLISHED"

    # Verify assignment detail
    asgn_resp = await client.get(f"/api/v1/assignments/{asgn.id}", headers=annotator_headers)
    assert asgn_resp.status_code == 200
    assert asgn_resp.json()["status"] == "PUBLISHED"
