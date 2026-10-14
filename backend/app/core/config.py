"""
Application configuration loaded from environment variables.
Never hardcode secrets here. Use .env or environment.
"""
from __future__ import annotations

import secrets
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Application ──────────────────────────────────────────
    APP_NAME: str = "NAS Annotation System"
    APP_VERSION: str = "2.0.0-dev"
    ENVIRONMENT: Literal["development", "testing", "production"] = "development"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"

    # ── Security ─────────────────────────────────────────────
    # Generate with: python3 -c "import secrets; print(secrets.token_hex(32))"
    SECRET_KEY: str = secrets.token_hex(32)  # override in production .env
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    ALGORITHM: str = "HS256"

    # ── Database ─────────────────────────────────────────────
    DATABASE_URL: str = "postgresql://annotationuser:changeme@localhost:5432/annotationdb"

    # ── CORS ─────────────────────────────────────────────────
    # Comma-separated list of allowed origins
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    # ── Rate limiting (auth endpoints) ───────────────────────
    AUTH_RATE_LIMIT_PER_MINUTE: int = 10

    # ── Heartbeat ────────────────────────────────────────────
    HEARTBEAT_STALE_MINUTES: int = 30

    # ── Bootstrap admin (first run only) ─────────────────────
    FIRST_ADMIN_USERNAME: str = ""
    FIRST_ADMIN_PASSWORD: str = ""  # set via env, never committed
    BOOTSTRAP_ADMIN_USER: str = ""
    BOOTSTRAP_ADMIN_PASSWORD: str = ""

    @property
    def bootstrap_username(self) -> str:
        return self.BOOTSTRAP_ADMIN_USER or self.FIRST_ADMIN_USERNAME

    @property
    def bootstrap_password(self) -> str:
        return self.BOOTSTRAP_ADMIN_PASSWORD or self.FIRST_ADMIN_PASSWORD

    # ── Annotation workflow ───────────────────────────────────
    ANNOTATION_STABLE_SECONDS: int = 15
    UPLOAD_GRACE_SECONDS: int = 20
    BACKUP_RETENTION_DAYS: int = 2
    MAX_ACTIVE_ASSIGNMENTS_PER_USER: int = 1
    DEFAULT_BATCH_SIZE: int = 200


settings = Settings()
