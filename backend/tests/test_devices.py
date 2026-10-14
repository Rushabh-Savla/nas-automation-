"""
Device registration, heartbeat, and listing tests.
"""
from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.models.users import User


@pytest.mark.asyncio
async def test_register_device(client: AsyncClient, annotator_token: str) -> None:
    payload = {
        "device_key": "linux-pc-annotator-001-uuid",
        "hostname": "annotator-station-1",
        "os_info": "Ubuntu 22.04 LTS (x86_64)",
        "agent_version": "2.0.0",
    }
    resp = await client.post(
        "/api/v1/devices/register",
        json=payload,
        headers={"Authorization": f"Bearer {annotator_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["device_key"] == "linux-pc-annotator-001-uuid"
    assert data["hostname"] == "annotator-station-1"
    assert data["is_active"] is True


@pytest.mark.asyncio
async def test_device_heartbeat(client: AsyncClient, annotator_token: str) -> None:
    # First register
    reg_resp = await client.post(
        "/api/v1/devices/register",
        json={"device_key": "heartbeat-test-device-uuid", "hostname": "station-hb"},
        headers={"Authorization": f"Bearer {annotator_token}"},
    )
    device_id = reg_resp.json()["id"]

    # Send heartbeat
    hb_resp = await client.post(
        f"/api/v1/devices/{device_id}/heartbeat",
        json={"agent_version": "2.0.1"},
        headers={"Authorization": f"Bearer {annotator_token}"},
    )
    assert hb_resp.status_code == 204

    # List devices to verify heartbeat was recorded
    list_resp = await client.get(
        "/api/v1/devices",
        headers={"Authorization": f"Bearer {annotator_token}"},
    )
    assert list_resp.status_code == 200
    devices = list_resp.json()
    matching = [d for d in devices if d["id"] == device_id]
    assert len(matching) == 1
    assert matching[0]["last_heartbeat"] is not None
