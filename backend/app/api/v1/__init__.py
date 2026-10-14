"""
API v1 router composition.
"""
from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.assignments import router as assignments_router
from app.api.v1.audit import router as audit_router
from app.api.v1.auth import router as auth_router
from app.api.v1.datasets import router as datasets_router
from app.api.v1.devices import router as devices_router
from app.api.v1.health import router as health_router
from app.api.v1.submissions import router as submissions_router
from app.api.v1.users import router as users_router

v1_router = APIRouter(prefix="/v1")
v1_router.include_router(health_router)
v1_router.include_router(auth_router)
v1_router.include_router(users_router)
v1_router.include_router(devices_router)
v1_router.include_router(audit_router)
v1_router.include_router(datasets_router)
v1_router.include_router(assignments_router)
v1_router.include_router(submissions_router)

__all__ = ["v1_router"]
