"""
Authentication and user management service.

Business rules live here, not in route handlers.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from jose import JWTError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.models.users import AuditEvent, Device, Session, User, UserRole
from app.schemas.users import (
    DeviceRegisterRequest,
    LoginRequest,
    TokenResponse,
    UserCreate,
    UserUpdate,
)
from app.security.hashing import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    needs_rehash,
    verify_password,
)

log = get_logger(__name__)


def _hash_token(token: str) -> str:
    """Store only SHA-256 of the opaque refresh token, never the token itself."""
    return hashlib.sha256(token.encode()).hexdigest()


# ── Authentication ────────────────────────────────────────────────────────────

async def login(
    db: AsyncSession,
    req: LoginRequest,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> TokenResponse:
    """
    Authenticate a user. Returns token pair on success.
    Always produces a response that takes similar time whether
    the username exists or not (timing-safe).
    """
    result = await db.execute(select(User).where(User.username == req.username))
    user: User | None = result.scalar_one_or_none()

    # Always verify even for missing users to prevent timing attacks
    _dummy_hash = "$argon2id$v=19$m=65536,t=2,p=2$aaaaaaaaaaaaaaaaaaaaaaa$aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    pw_ok = verify_password(req.password, user.password_hash if user else _dummy_hash)

    if not pw_ok or user is None:
        await _record_audit(
            db,
            event_type="LOGIN_FAILED",
            details={"reason": "invalid_credentials", "username_attempted": req.username[:32]},
            ip_address=ip_address,
        )
        from fastapi import HTTPException, status
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )

    if not user.is_active:
        await _record_audit(
            db,
            actor_user_id=user.id,
            event_type="LOGIN_FAILED",
            details={"reason": "account_disabled"},
            ip_address=ip_address,
        )
        from fastapi import HTTPException, status
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled",
        )

    # Rehash if parameters changed
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(req.password)

    # Create refresh token (stored hashed)
    raw_refresh = secrets.token_urlsafe(48)
    session = Session(
        user_id=user.id,
        token_hash=_hash_token(raw_refresh),
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        ip_address=ip_address,
        user_agent=user_agent,
    )
    db.add(session)
    await db.flush()

    # Update last login
    user.last_login_at = datetime.now(timezone.utc)

    await _record_audit(
        db,
        actor_user_id=user.id,
        event_type="LOGIN_SUCCESS",
        ip_address=ip_address,
    )

    access = create_access_token({"sub": str(user.id), "role": user.role})
    return TokenResponse(
        access_token=access,
        refresh_token=raw_refresh,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


async def logout(db: AsyncSession, raw_refresh: str) -> None:
    token_hash = _hash_token(raw_refresh)
    await db.execute(
        update(Session)
        .where(Session.token_hash == token_hash)
        .values(revoked_at=datetime.now(timezone.utc))
    )


async def refresh_access_token(
    db: AsyncSession,
    raw_refresh: str,
) -> TokenResponse:
    token_hash = _hash_token(raw_refresh)
    result = await db.execute(
        select(Session).where(
            Session.token_hash == token_hash,
            Session.revoked_at.is_(None),
            Session.expires_at > datetime.now(timezone.utc),
        )
    )
    session: Session | None = result.scalar_one_or_none()
    if session is None:
        from fastapi import HTTPException, status
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token")

    user_result = await db.execute(select(User).where(User.id == session.user_id))
    user: User | None = user_result.scalar_one_or_none()
    if user is None or not user.is_active:
        from fastapi import HTTPException, status
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account unavailable")

    access = create_access_token({"sub": str(user.id), "role": user.role})
    new_raw_refresh = secrets.token_urlsafe(48)
    # Rotate refresh token
    session.token_hash = _hash_token(new_raw_refresh)
    session.expires_at = datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    return TokenResponse(
        access_token=access,
        refresh_token=new_raw_refresh,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


# ── User management ───────────────────────────────────────────────────────────

async def create_user(
    db: AsyncSession,
    data: UserCreate,
    actor_user_id: int,
) -> User:
    from sqlalchemy.exc import IntegrityError
    from fastapi import HTTPException, status

    user = User(
        username=data.username,
        display_name=data.display_name or data.username,
        email=data.email,
        password_hash=hash_password(data.password),
        role=data.role,
        is_active=True,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Username '{data.username}' is already taken",
        )

    await _record_audit(
        db,
        actor_user_id=actor_user_id,
        event_type="USER_CREATED",
        target_type="user",
        target_id=user.id,
        details={"username": user.username, "role": user.role},
    )
    log.info("user_created", username=user.username, role=user.role, actor=actor_user_id)
    return user


async def update_user(
    db: AsyncSession,
    user_id: int,
    data: UserUpdate,
    actor_user_id: int,
) -> User:
    from fastapi import HTTPException, status

    result = await db.execute(select(User).where(User.id == user_id))
    user: User | None = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    changes: dict = {}
    if data.display_name is not None:
        user.display_name = data.display_name
        changes["display_name"] = data.display_name
    if data.email is not None:
        user.email = data.email
        changes["email"] = data.email
    if data.role is not None:
        user.role = data.role
        changes["role"] = data.role
    if data.is_active is not None:
        user.is_active = data.is_active
        changes["is_active"] = data.is_active

    await _record_audit(
        db,
        actor_user_id=actor_user_id,
        event_type="USER_UPDATED",
        target_type="user",
        target_id=user_id,
        details=changes,
    )
    return user


async def reset_user_password(
    db: AsyncSession,
    user_id: int,
    new_password: str,
    actor_user_id: int,
) -> None:
    from fastapi import HTTPException, status

    result = await db.execute(select(User).where(User.id == user_id))
    user: User | None = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    user.password_hash = hash_password(new_password)
    # Revoke all existing sessions for this user
    await db.execute(
        update(Session)
        .where(Session.user_id == user_id, Session.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    await _record_audit(
        db,
        actor_user_id=actor_user_id,
        event_type="USER_PASSWORD_RESET",
        target_type="user",
        target_id=user_id,
    )
    log.info("user_password_reset", target_user_id=user_id, actor=actor_user_id)


async def revoke_user_sessions(
    db: AsyncSession,
    user_id: int,
    actor_user_id: int,
) -> int:
    result = await db.execute(
        update(Session)
        .where(Session.user_id == user_id, Session.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    count = result.rowcount
    await _record_audit(
        db,
        actor_user_id=actor_user_id,
        event_type="SESSIONS_REVOKED",
        target_type="user",
        target_id=user_id,
        details={"sessions_revoked": count},
    )
    return count


# ── Device management ─────────────────────────────────────────────────────────

async def register_device(
    db: AsyncSession,
    user_id: int,
    req: DeviceRegisterRequest,
) -> Device:
    from sqlalchemy.exc import IntegrityError
    from fastapi import HTTPException, status

    result = await db.execute(
        select(Device).where(Device.device_key == req.device_key)
    )
    existing: Device | None = result.scalar_one_or_none()
    if existing is not None:
        if existing.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Device key already registered to another user",
            )
        # Update info for returning device
        existing.hostname = req.hostname
        existing.os_info = req.os_info
        existing.agent_version = req.agent_version
        existing.is_active = True
        return existing

    device = Device(
        user_id=user_id,
        device_key=req.device_key,
        hostname=req.hostname,
        os_info=req.os_info,
        agent_version=req.agent_version,
        is_active=True,
    )
    db.add(device)
    await db.flush()
    await _record_audit(
        db,
        actor_user_id=user_id,
        actor_device_id=device.id,
        event_type="DEVICE_REGISTERED",
        target_type="device",
        target_id=device.id,
        details={"device_key": req.device_key, "hostname": req.hostname},
    )
    return device


async def record_heartbeat(
    db: AsyncSession,
    device_id: int,
    user_id: int,
    agent_version: str | None = None,
) -> None:
    from fastapi import HTTPException, status

    result = await db.execute(
        select(Device).where(Device.id == device_id, Device.user_id == user_id)
    )
    device: Device | None = result.scalar_one_or_none()
    if device is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    device.last_heartbeat = datetime.now(timezone.utc)
    if agent_version:
        device.agent_version = agent_version


# ── Audit helper ─────────────────────────────────────────────────────────────

async def _record_audit(
    db: AsyncSession,
    event_type: str,
    actor_user_id: int | None = None,
    actor_device_id: int | None = None,
    target_type: str | None = None,
    target_id: int | None = None,
    details: dict | None = None,
    ip_address: str | None = None,
) -> None:
    event = AuditEvent(
        actor_user_id=actor_user_id,
        actor_device_id=actor_device_id,
        event_type=event_type,
        target_type=target_type,
        target_id=target_id,
        details=details,
        ip_address=ip_address,
    )
    db.add(event)
    # Audit events are flushed with the transaction; no separate commit needed here.


# ── Bootstrap ─────────────────────────────────────────────────────────────────

async def bootstrap_admin(db: AsyncSession, username: str, password: str) -> User | None:
    """
    Create the first administrator account if it does not already exist.
    Safe to call multiple times: does nothing if admin already exists.
    Must NOT be called with hardcoded credentials in production.
    """
    result = await db.execute(select(User).where(User.username == username))
    existing = result.scalar_one_or_none()
    if existing is not None:
        log.info("bootstrap_admin_skipped", reason="admin_already_exists", username=username)
        return None

    admin = User(
        username=username,
        display_name="Administrator",
        password_hash=hash_password(password),
        role=UserRole.MASTER.value,
        is_active=True,
    )
    db.add(admin)
    await db.flush()
    await _record_audit(
        db,
        actor_user_id=admin.id,
        event_type="ADMIN_BOOTSTRAPPED",
        target_type="user",
        target_id=admin.id,
        details={"username": username},
    )
    log.info("bootstrap_admin_created", username=username)
    return admin
