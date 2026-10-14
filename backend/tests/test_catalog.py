"""
Catalog and dataset tests: registration, deterministic scanning, versioning, image queries.
"""
from __future__ import annotations

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_create_dataset(client: AsyncClient, admin_token: str) -> None:
    resp = await client.post(
        "/api/v1/datasets",
        json={
            "name": "solar_panel_defects_v1",
            "description": "High resolution drone inspection images",
            "nas_path": "NAS_REMOTE:/data/solar_panel_defects",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "solar_panel_defects_v1"
    assert data["is_active"] is True


@pytest.mark.asyncio
async def test_annotator_cannot_create_dataset(client: AsyncClient, annotator_token: str) -> None:
    resp = await client.post(
        "/api/v1/datasets",
        json={"name": "forbidden_ds", "nas_path": "/path"},
        headers={"Authorization": f"Bearer {annotator_token}"},
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_catalog_scan_and_deterministic_order(client: AsyncClient, admin_token: str) -> None:
    # 1. Create dataset
    ds_resp = await client.post(
        "/api/v1/datasets",
        json={"name": "scan_test_ds", "nas_path": "NAS:/scan_test"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    ds_id = ds_resp.json()["id"]

    # 2. Mock discovered files in non-sorted order (image_10, image_2, image_1)
    discovered = [
        {"relative_path": "batchA/image_10.jpg", "filename": "image_10.jpg", "file_size": 1024},
        {"relative_path": "batchA/image_2.jpg", "filename": "image_2.jpg", "file_size": 2048},
        {"relative_path": "batchA/image_1.jpg", "filename": "image_1.jpg", "file_size": 4096},
    ]

    scan_resp = await client.post(
        f"/api/v1/datasets/{ds_id}/scan",
        json=discovered,
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert scan_resp.status_code == 200
    rev = scan_resp.json()
    assert rev["revision_number"] == 1
    assert rev["image_count"] == 3

    # 3. Query images to verify natural sorting: image_1, image_2, image_10
    img_resp = await client.get(
        f"/api/v1/datasets/{ds_id}/images",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert img_resp.status_code == 200
    items = img_resp.json()["items"]
    assert len(items) == 3
    assert items[0]["catalog_position"] == 1
    assert items[0]["filename"] == "image_1.jpg"
    assert items[1]["catalog_position"] == 2
    assert items[1]["filename"] == "image_2.jpg"
    assert items[2]["catalog_position"] == 3
    assert items[2]["filename"] == "image_10.jpg"


@pytest.mark.asyncio
async def test_incremental_scan_preserves_existing_positions(client: AsyncClient, admin_token: str) -> None:
    ds_resp = await client.post(
        "/api/v1/datasets",
        json={"name": "incremental_ds", "nas_path": "NAS:/inc"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    ds_id = ds_resp.json()["id"]

    # Scan 1: files A and B
    files_1 = [
        {"relative_path": "img_01.jpg", "filename": "img_01.jpg", "file_size": 100},
        {"relative_path": "img_02.jpg", "filename": "img_02.jpg", "file_size": 200},
    ]
    await client.post(f"/api/v1/datasets/{ds_id}/scan", json=files_1, headers={"Authorization": f"Bearer {admin_token}"})

    # Scan 2: files A, B and new file C (img_00.jpg which would otherwise sort before img_01)
    files_2 = [
        {"relative_path": "img_00.jpg", "filename": "img_00.jpg", "file_size": 50},
        {"relative_path": "img_01.jpg", "filename": "img_01.jpg", "file_size": 100},
        {"relative_path": "img_02.jpg", "filename": "img_02.jpg", "file_size": 200},
    ]
    rev2_resp = await client.post(
        f"/api/v1/datasets/{ds_id}/scan", json=files_2, headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert rev2_resp.status_code == 200
    assert rev2_resp.json()["revision_number"] == 2
    assert rev2_resp.json()["image_count"] == 3

    # Verify positions: img_01 is still 1, img_02 is still 2, new img_00 is appended as 3!
    img_resp = await client.get(
        f"/api/v1/datasets/{ds_id}/images", headers={"Authorization": f"Bearer {admin_token}"}
    )
    items = img_resp.json()["items"]
    pos_map = {it["filename"]: it["catalog_position"] for it in items}
    assert pos_map["img_01.jpg"] == 1
    assert pos_map["img_02.jpg"] == 2
    assert pos_map["img_00.jpg"] == 3
