"""
Assignment engine tests: Mode A exact range, Mode B batch, atomic reservations,
concurrency safety, lease generation fencing, and reassignment.
"""
from __future__ import annotations

import asyncio
import pytest
from httpx import AsyncClient

from app.models.users import User


async def _create_test_dataset_with_images(client: AsyncClient, admin_token: str, count: int = 10) -> int:
    """Helper: create dataset and scan N test images."""
    import secrets
    name = f"dataset_{secrets.token_hex(4)}"
    ds_resp = await client.post(
        "/api/v1/datasets",
        json={"name": name, "nas_path": f"NAS:/{name}"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    ds_id = ds_resp.json()["id"]

    discovered = [
        {
            "relative_path": f"images/img_{i:04d}.jpg",
            "filename": f"img_{i:04d}.jpg",
            "file_size": 1000 + i,
        }
        for i in range(1, count + 1)
    ]
    await client.post(
        f"/api/v1/datasets/{ds_id}/scan",
        json=discovered,
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    return ds_id


@pytest.mark.asyncio
async def test_exact_range_assignment_success(
    client: AsyncClient, admin_token: str, annotator_user: User
) -> None:
    ds_id = await _create_test_dataset_with_images(client, admin_token, count=10)

    resp = await client.post(
        "/api/v1/assignments/range",
        json={
            "dataset_id": ds_id,
            "user_id": annotator_user.id,
            "start_pos": 1,
            "end_pos": 5,
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["mode"] == "EXACT_RANGE"
    assert data["start_pos"] == 1
    assert data["end_pos"] == 5
    assert data["image_count"] == 5
    assert data["generation"] == 1
    assert data["status"] == "ACTIVE"


@pytest.mark.asyncio
async def test_exact_range_validation_errors(
    client: AsyncClient, admin_token: str, annotator_user: User
) -> None:
    ds_id = await _create_test_dataset_with_images(client, admin_token, count=5)

    target_user_id = annotator_user.id

    # Inverted range (end < start)
    inv_resp = await client.post(
        "/api/v1/assignments/range",
        json={
            "dataset_id": ds_id,
            "user_id": target_user_id,
            "start_pos": 4,
            "end_pos": 2,
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert inv_resp.status_code == 422

    # Out of catalog range
    oob_resp = await client.post(
        "/api/v1/assignments/range",
        json={
            "dataset_id": ds_id,
            "user_id": target_user_id,
            "start_pos": 1,
            "end_pos": 100,
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert oob_resp.status_code == 400
    assert "exceeds catalog" in oob_resp.json()["detail"]


@pytest.mark.asyncio
async def test_overlapping_range_assignment_rejected(
    client: AsyncClient, admin_token: str, annotator_user: User
) -> None:
    ds_id = await _create_test_dataset_with_images(client, admin_token, count=10)

    # First assignment: 1 to 5
    resp1 = await client.post(
        "/api/v1/assignments/range",
        json={
            "dataset_id": ds_id,
            "user_id": annotator_user.id,
            "start_pos": 1,
            "end_pos": 5,
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp1.status_code == 201

    # Overlapping assignment: 4 to 8 (4 and 5 overlap)
    resp2 = await client.post(
        "/api/v1/assignments/range",
        json={
            "dataset_id": ds_id,
            "user_id": annotator_user.id,
            "start_pos": 4,
            "end_pos": 8,
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp2.status_code == 409
    assert "already actively assigned" in resp2.json()["detail"]["message"]


@pytest.mark.asyncio
async def test_concurrent_overlapping_assignments_prevent_duplicate_ownership(
    client: AsyncClient, admin_token: str, annotator_user: User, admin_user: User
) -> None:
    """
    CRITICAL TEST: Two requests simultaneously attempting to claim overlapping ranges.
    Exactly one must succeed, and the other must be rejected.
    Zero images may end up with more than one active owner.
    """
    ds_id = await _create_test_dataset_with_images(client, admin_token, count=10)
    u1_id = annotator_user.id
    u2_id = admin_user.id

    # Request 1: images 1..5
    req1 = client.post(
        "/api/v1/assignments/range",
        json={
            "dataset_id": ds_id,
            "user_id": u1_id,
            "start_pos": 1,
            "end_pos": 5,
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    # Request 2: images 3..7 (overlaps on 3, 4, 5)
    req2 = client.post(
        "/api/v1/assignments/range",
        json={
            "dataset_id": ds_id,
            "user_id": u2_id,
            "start_pos": 3,
            "end_pos": 7,
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )

    res1, res2 = await asyncio.gather(req1, req2)
    statuses = [res1.status_code, res2.status_code]

    # Exactly one 201 and one 409
    assert 201 in statuses, f"Expected one 201 created, got {statuses}"
    assert 409 in statuses, f"Expected one 409 conflict, got {statuses}"


@pytest.mark.asyncio
async def test_batch_allocation(
    client: AsyncClient, admin_token: str, annotator_user: User
) -> None:
    ds_id = await _create_test_dataset_with_images(client, admin_token, count=15)

    # Allocate batch of 5
    resp = await client.post(
        "/api/v1/assignments/batch",
        json={
            "dataset_id": ds_id,
            "user_id": annotator_user.id,
            "batch_size": 5,
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["mode"] == "BATCH_SIZE"
    assert data["image_count"] == 5
    assert data["start_pos"] == 1
    assert data["end_pos"] == 5

    # Second batch gets the next 5 (6..10)
    resp2 = await client.post(
        "/api/v1/assignments/batch",
        json={
            "dataset_id": ds_id,
            "user_id": annotator_user.id,
            "batch_size": 5,
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp2.status_code == 201
    data2 = resp2.json()
    assert data2["start_pos"] == 6
    assert data2["end_pos"] == 10


@pytest.mark.asyncio
async def test_manifest_and_fencing(
    client: AsyncClient, admin_token: str, annotator_user: User, annotator_token: str
) -> None:
    ds_id = await _create_test_dataset_with_images(client, admin_token, count=5)

    # 1. Create assignment
    asgn_resp = await client.post(
        "/api/v1/assignments/range",
        json={
            "dataset_id": ds_id,
            "user_id": annotator_user.id,
            "start_pos": 1,
            "end_pos": 3,
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    asgn_id = asgn_resp.json()["id"]

    # 2. Get manifest
    man_resp = await client.get(
        f"/api/v1/assignments/{asgn_id}/manifest",
        headers={"Authorization": f"Bearer {annotator_token}"},
    )
    assert man_resp.status_code == 200
    manifest = man_resp.json()
    assert manifest["assignment_id"] == asgn_id
    assert manifest["generation"] == 1
    assert len(manifest["items"]) == 3

    # 3. Get item id to update disposition
    detail_resp = await client.get(
        f"/api/v1/assignments/{asgn_id}",
        headers={"Authorization": f"Bearer {annotator_token}"},
    )
    item_id = detail_resp.json()["items"][0]["id"]

    # 4. Valid disposition update with generation 1 succeeds
    disp_resp = await client.patch(
        f"/api/v1/assignments/{asgn_id}/items/{item_id}/disposition?generation=1",
        json={"disposition": "BACKGROUND_NEGATIVE"},
        headers={"Authorization": f"Bearer {annotator_token}"},
    )
    assert disp_resp.status_code == 200
    assert disp_resp.json()["disposition"] == "BACKGROUND_NEGATIVE"

    # 5. Stale generation token (e.g. 99) is rejected with 409
    stale_resp = await client.patch(
        f"/api/v1/assignments/{asgn_id}/items/{item_id}/disposition?generation=99",
        json={"disposition": "ANNOTATED"},
        headers={"Authorization": f"Bearer {annotator_token}"},
    )
    assert stale_resp.status_code == 409
    assert "Stale lease generation" in stale_resp.json()["detail"]


@pytest.mark.asyncio
async def test_cancellation_releases_reservation(
    client: AsyncClient, admin_token: str, annotator_user: User
) -> None:
    ds_id = await _create_test_dataset_with_images(client, admin_token, count=5)

    # Create assignment
    asgn_resp = await client.post(
        "/api/v1/assignments/range",
        json={
            "dataset_id": ds_id,
            "user_id": annotator_user.id,
            "start_pos": 1,
            "end_pos": 3,
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    asgn_id = asgn_resp.json()["id"]

    # Cancel assignment
    cancel_resp = await client.post(
        f"/api/v1/assignments/{asgn_id}/cancel",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "CANCELLED"
    assert cancel_resp.json()["generation"] == 2

    # Now images 1..3 can be assigned again without conflict!
    re_resp = await client.post(
        "/api/v1/assignments/range",
        json={
            "dataset_id": ds_id,
            "user_id": annotator_user.id,
            "start_pos": 1,
            "end_pos": 3,
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert re_resp.status_code == 201
