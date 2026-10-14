"""
Authentication tests: login, token issuance, refresh, logout, profile inspection.
"""
from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.users import User


@pytest.mark.asyncio
async def test_health_check(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"


@pytest.mark.asyncio
async def test_login_success(client: AsyncClient, admin_user: User) -> None:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin_test", "password": "admin_pass123"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "bearer"
    assert data["expires_in"] > 0


@pytest.mark.asyncio
async def test_login_invalid_password(client: AsyncClient, admin_user: User) -> None:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin_test", "password": "wrong_password"},
    )
    assert resp.status_code == 401
    assert "Invalid credentials" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_login_nonexistent_user(client: AsyncClient) -> None:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"username": "does_not_exist", "password": "wrong_password"},
    )
    assert resp.status_code == 401
    assert "Invalid credentials" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_login_disabled_account(client: AsyncClient, db_session: AsyncSession) -> None:
    from app.security.hashing import hash_password
    disabled_user = User(
        username="disabled_test",
        display_name="Disabled User",
        password_hash=hash_password("password123"),
        role="ANNOTATOR",
        is_active=False,
    )
    db_session.add(disabled_user)
    await db_session.commit()

    resp = await client.post(
        "/api/v1/auth/login",
        json={"username": "disabled_test", "password": "password123"},
    )
    assert resp.status_code == 403
    assert "disabled" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_refresh_token_rotation(client: AsyncClient, admin_user: User) -> None:
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin_test", "password": "admin_pass123"},
    )
    raw_refresh = login_resp.json()["refresh_token"]

    refresh_resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": raw_refresh},
    )
    assert refresh_resp.status_code == 200
    new_data = refresh_resp.json()
    assert "access_token" in new_data
    assert "refresh_token" in new_data
    assert new_data["refresh_token"] != raw_refresh

    # Old refresh token is rotated and can no longer be used
    stale_resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": raw_refresh},
    )
    assert stale_resp.status_code == 401


@pytest.mark.asyncio
async def test_logout(client: AsyncClient, admin_user: User) -> None:
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin_test", "password": "admin_pass123"},
    )
    raw_refresh = login_resp.json()["refresh_token"]

    logout_resp = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": raw_refresh},
    )
    assert logout_resp.status_code == 204

    # Using the token after logout fails
    refresh_resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": raw_refresh},
    )
    assert refresh_resp.status_code == 401


@pytest.mark.asyncio
async def test_auth_me_authenticated(client: AsyncClient, admin_user: User, admin_token: str) -> None:
    resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["username"] == "admin_test"
    assert data["role"] == "MASTER"


@pytest.mark.asyncio
async def test_auth_me_unauthenticated(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/auth/me")
    assert resp.status_code == 401
