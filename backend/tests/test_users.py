"""
User management and RBAC tests: creation, permissions, updates, password reset, session revocation.
"""
from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.models.users import User


@pytest.mark.asyncio
async def test_admin_can_list_users(client: AsyncClient, admin_token: str) -> None:
    resp = await client.get(
        "/api/v1/users",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert data["total"] >= 1


@pytest.mark.asyncio
async def test_annotator_cannot_list_users(client: AsyncClient, annotator_token: str) -> None:
    resp = await client.get(
        "/api/v1/users",
        headers={"Authorization": f"Bearer {annotator_token}"},
    )
    assert resp.status_code == 403
    assert "Insufficient permissions" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_admin_can_create_user(client: AsyncClient, admin_token: str) -> None:
    payload = {
        "username": "pc_annotator_01",
        "display_name": "PC 1 Annotator",
        "email": "pc1@domain.local",
        "password": "StrongPassword987!",
        "role": "ANNOTATOR",
    }
    resp = await client.post(
        "/api/v1/users",
        json=payload,
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["username"] == "pc_annotator_01"
    assert data["role"] == "ANNOTATOR"
    assert data["is_active"] is True
    assert "password" not in data
    assert "password_hash" not in data


@pytest.mark.asyncio
async def test_duplicate_username_rejected(client: AsyncClient, admin_token: str) -> None:
    payload = {
        "username": "duplicate_user",
        "display_name": "User 1",
        "password": "Password123!",
        "role": "ANNOTATOR",
    }
    resp1 = await client.post(
        "/api/v1/users",
        json=payload,
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp1.status_code == 201

    resp2 = await client.post(
        "/api/v1/users",
        json=payload,
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp2.status_code == 409
    assert "already taken" in resp2.json()["detail"]


@pytest.mark.asyncio
async def test_admin_can_update_user(client: AsyncClient, admin_token: str) -> None:
    # Create a dedicated user to test updates on
    create_resp = await client.post(
        "/api/v1/users",
        json={
            "username": "user_to_update",
            "display_name": "Before Update",
            "password": "PasswordBefore123!",
            "role": "ANNOTATOR",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    user_id = create_resp.json()["id"]

    resp = await client.patch(
        f"/api/v1/users/{user_id}",
        json={"display_name": "Updated Name", "is_active": False},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["display_name"] == "Updated Name"
    assert data["is_active"] is False


@pytest.mark.asyncio
async def test_admin_can_reset_password(client: AsyncClient, admin_token: str, annotator_user: User) -> None:
    resp = await client.post(
        f"/api/v1/users/{annotator_user.id}/reset-password",
        json={"new_password": "NewSecretPassword123!"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 204

    # Verify user can log in with new password
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"username": annotator_user.username, "password": "NewSecretPassword123!"},
    )
    assert login_resp.status_code == 200


@pytest.mark.asyncio
async def test_annotator_cannot_view_other_user(
    client: AsyncClient, admin_user: User, annotator_token: str
) -> None:
    resp = await client.get(
        f"/api/v1/users/{admin_user.id}",
        headers={"Authorization": f"Bearer {annotator_token}"},
    )
    assert resp.status_code == 403
