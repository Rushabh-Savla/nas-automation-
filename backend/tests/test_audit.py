"""
Audit events log inspection and permission tests.
"""
from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.models.users import User


@pytest.mark.asyncio
async def test_admin_can_query_audit_logs(client: AsyncClient, admin_token: str) -> None:
    resp = await client.get(
        "/api/v1/audit-events",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert "total" in data


@pytest.mark.asyncio
async def test_annotator_cannot_query_audit_logs(client: AsyncClient, annotator_token: str) -> None:
    resp = await client.get(
        "/api/v1/audit-events",
        headers={"Authorization": f"Bearer {annotator_token}"},
    )
    assert resp.status_code == 403
    assert "Insufficient permissions" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_audit_logs_record_actions(client: AsyncClient, admin_token: str) -> None:
    # Action 1: Create a user
    create_resp = await client.post(
        "/api/v1/users",
        json={
            "username": "audited_user_test",
            "display_name": "Audit Test",
            "password": "PasswordTest123!",
            "role": "ANNOTATOR",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert create_resp.status_code == 201

    # Action 2: Check audit events
    audit_resp = await client.get(
        "/api/v1/audit-events?event_type=USER_CREATED",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert audit_resp.status_code == 200
    events = audit_resp.json()["items"]
    matching = [e for e in events if e.get("details", {}).get("username") == "audited_user_test"]
    assert len(matching) >= 1
    event = matching[0]
    assert event["event_type"] == "USER_CREATED"
    assert event["target_type"] == "user"
