"""
Pytest fixtures for backend tests.
Uses an in-memory SQLite database via aiosqlite for fast isolated tests.
"""
from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from typing import Any

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

# Force test environment variables before importing app
os.environ["ENVIRONMENT"] = "testing"
os.environ["SECRET_KEY"] = "test-secret-key-for-testing-purposes-only-32bytes"
os.environ["ACCESS_TOKEN_EXPIRE_MINUTES"] = "30"
os.environ["REFRESH_TOKEN_EXPIRE_DAYS"] = "7"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"

from app.core.database import Base, get_db
from app.main import app
from app.models.users import User, UserRole
from app.security.hashing import create_access_token, hash_password

# In-memory test engine with StaticPool so all connections share the same memory DB
test_engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestSessionLocal = async_sessionmaker(
    test_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


@pytest_asyncio.fixture(scope="session", autouse=True)
async def init_test_db() -> AsyncGenerator[None, None]:
    """Create all tables in the in-memory SQLite database for test session."""
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await test_engine.dispose()


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Provide a clean, isolated database transaction for each test function."""
    async with TestSessionLocal() as session:
        yield session
        await session.rollback()


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    """Async test HTTP client with get_db dependency overridden."""
    async def _get_test_db() -> AsyncGenerator[AsyncSession, None]:
        async with TestSessionLocal() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = _get_test_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def admin_user(db_session: AsyncSession) -> User:
    """Create a test Master admin user."""
    from sqlalchemy import select
    res = await db_session.execute(select(User).where(User.username == "admin_test"))
    user = res.scalar_one_or_none()
    if user:
        return user

    user = User(
        username="admin_test",
        display_name="Master Admin",
        email="admin@test.local",
        password_hash=hash_password("admin_pass123"),
        role=UserRole.MASTER.value,
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()
    await db_session.commit()
    return user


@pytest.fixture
def admin_token(admin_user: User) -> str:
    """Generate a valid JWT for the Master admin user."""
    return create_access_token({"sub": str(admin_user.id), "role": admin_user.role})


@pytest_asyncio.fixture
async def annotator_user(db_session: AsyncSession) -> User:
    """Create a test Annotator user."""
    from sqlalchemy import select
    res = await db_session.execute(select(User).where(User.username == "annotator_test"))
    user = res.scalar_one_or_none()
    if user:
        return user

    user = User(
        username="annotator_test",
        display_name="Test Annotator",
        email="annotator@test.local",
        password_hash=hash_password("annotator_pass123"),
        role=UserRole.ANNOTATOR.value,
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()
    await db_session.commit()
    return user


@pytest.fixture
def annotator_token(annotator_user: User) -> str:
    """Generate a valid JWT for the Annotator user."""
    return create_access_token({"sub": str(annotator_user.id), "role": annotator_user.role})


@pytest.fixture
def admin_headers(admin_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture
def annotator_headers(annotator_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {annotator_token}"}

