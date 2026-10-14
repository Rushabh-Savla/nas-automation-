"""
SQLAlchemy ORM models: users, sessions, devices, audit_events, system_settings.

Phase 1 models only. Catalog, assignment, and sync models are added in Phase 2.
"""
from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


PK_BIGINT = BigInteger().with_variant(Integer, "sqlite")
FK_BIGINT = BigInteger().with_variant(Integer, "sqlite")


class UserRole(str, enum.Enum):
    MASTER = "MASTER"
    ANNOTATOR = "ANNOTATOR"
    REVIEWER = "REVIEWER"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    email: Mapped[str | None] = mapped_column(String(256), nullable=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(
        String(16), nullable=False, default=UserRole.ANNOTATOR.value
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    sessions: Mapped[list["Session"]] = relationship(
        "Session", back_populates="user", cascade="all, delete-orphan"
    )
    devices: Mapped[list["Device"]] = relationship(
        "Device", back_populates="user", foreign_keys="[Device.user_id]"
    )
    audit_events: Mapped[list["AuditEvent"]] = relationship(
        "AuditEvent", back_populates="actor_user", foreign_keys="[AuditEvent.actor_user_id]"
    )


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        FK_BIGINT, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    device_id: Mapped[int | None] = mapped_column(
        FK_BIGINT, ForeignKey("devices.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)

    user: Mapped["User"] = relationship("User", back_populates="sessions")

    __table_args__ = (
        Index("idx_sessions_user", "user_id"),
        Index(
            "idx_sessions_expires",
            "expires_at",
            postgresql_where="revoked_at IS NULL",
        ),
    )


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        FK_BIGINT, ForeignKey("users.id"), nullable=False
    )
    device_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    hostname: Mapped[str | None] = mapped_column(String(256), nullable=True)
    os_info: Mapped[str | None] = mapped_column(Text, nullable=True)
    agent_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    registered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_heartbeat: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    user: Mapped["User"] = relationship(
        "User", back_populates="devices", foreign_keys=[user_id]
    )
    audit_events: Mapped[list["AuditEvent"]] = relationship(
        "AuditEvent",
        back_populates="actor_device",
        foreign_keys="[AuditEvent.actor_device_id]",
    )

    __table_args__ = (
        Index("idx_devices_user", "user_id"),
        Index("idx_devices_heartbeat", "last_heartbeat"),
    )


class AuditEvent(Base):
    """Immutable audit trail. Never update or delete rows from this table."""
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    actor_user_id: Mapped[int | None] = mapped_column(
        FK_BIGINT, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_device_id: Mapped[int | None] = mapped_column(
        FK_BIGINT, ForeignKey("devices.id", ondelete="SET NULL"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    target_id: Mapped[int | None] = mapped_column(FK_BIGINT, nullable=True)
    details: Mapped[dict | None] = mapped_column(
        JSONB(astext_type=Text()).with_variant(JSON(), "sqlite"), nullable=True
    )
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)

    actor_user: Mapped["User | None"] = relationship(
        "User",
        back_populates="audit_events",
        foreign_keys=[actor_user_id],
    )
    actor_device: Mapped["Device | None"] = relationship(
        "Device",
        back_populates="audit_events",
        foreign_keys=[actor_device_id],
    )

    __table_args__ = (
        Index("idx_audit_events_time", "occurred_at"),
        Index("idx_audit_events_actor", "actor_user_id", "occurred_at"),
        Index("idx_audit_events_target", "target_type", "target_id", "occurred_at"),
    )


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[int | None] = mapped_column(
        FK_BIGINT, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
