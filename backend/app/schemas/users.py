"""
Pydantic schemas for authentication and user management.
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, EmailStr, Field, field_validator


# ── Auth ──────────────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds


class RefreshRequest(BaseModel):
    refresh_token: str


# ── Users ─────────────────────────────────────────────────────────────────────

class UserBase(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_\-\.]+$")
    display_name: str = Field(default="", max_length=128)
    email: str | None = Field(default=None, max_length=256)
    role: str = Field(default="ANNOTATOR")

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        allowed = {"MASTER", "ANNOTATOR", "REVIEWER"}
        if v not in allowed:
            raise ValueError(f"Role must be one of: {', '.join(sorted(allowed))}")
        return v


class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=256)


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=128)
    email: str | None = Field(default=None, max_length=256)
    role: str | None = None
    is_active: bool | None = None

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str | None) -> str | None:
        if v is None:
            return v
        allowed = {"MASTER", "ANNOTATOR", "REVIEWER"}
        if v not in allowed:
            raise ValueError(f"Role must be one of: {', '.join(sorted(allowed))}")
        return v


class UserPasswordReset(BaseModel):
    new_password: str = Field(min_length=8, max_length=256)


class UserResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    username: str
    display_name: str
    email: str | None
    role: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
    last_login_at: datetime | None


class UserListResponse(BaseModel):
    items: list[UserResponse]
    total: int
    page: int
    page_size: int


# ── Devices ───────────────────────────────────────────────────────────────────

class DeviceRegisterRequest(BaseModel):
    device_key: str = Field(min_length=4, max_length=128)
    hostname: str | None = Field(default=None, max_length=256)
    os_info: str | None = Field(default=None, max_length=512)
    agent_version: str | None = Field(default=None, max_length=64)


class DeviceResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    user_id: int
    device_key: str
    hostname: str | None
    agent_version: str | None
    registered_at: datetime
    last_heartbeat: datetime | None
    is_active: bool


class HeartbeatRequest(BaseModel):
    agent_version: str | None = None
    status_summary: str | None = None


# ── Audit ─────────────────────────────────────────────────────────────────────

class AuditEventResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    occurred_at: datetime
    actor_user_id: int | None
    actor_device_id: int | None
    event_type: str
    target_type: str | None
    target_id: int | None
    details: dict | None
    ip_address: str | None


class AuditEventListResponse(BaseModel):
    items: list[AuditEventResponse]
    total: int
    page: int
    page_size: int


# ── Errors ────────────────────────────────────────────────────────────────────

class ErrorDetail(BaseModel):
    code: str
    message: str
    field: str | None = None


class ErrorResponse(BaseModel):
    errors: list[ErrorDetail]
