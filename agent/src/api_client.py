"""
HTTP client for communicating with the Central FastAPI backend.
"""
from __future__ import annotations

import json
from typing import Any

import httpx


class AgentAPIError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class StaleLeaseError(AgentAPIError):
    """Raised when server returns 409 Conflict due to an obsolete ownership lease generation."""
    pass


class CentralAPIClient:
    def __init__(self, base_url: str, token: str | None = None, timeout: float = 15.0):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout
        self._client = httpx.Client(base_url=self.base_url, timeout=self.timeout)

    def close(self) -> None:
        self._client.close()

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def login(self, username: str, password: str) -> str:
        """Authenticate and obtain JWT access token."""
        resp = self._client.post(
            "/auth/login",
            json={"username": username, "password": password},
        )
        if resp.status_code != 200:
            raise AgentAPIError(f"Login failed: {resp.text}", resp.status_code)
        data = resp.json()
        self.token = data["access_token"]
        return self.token

    def register_device(
        self, device_key: str, hostname: str, os_info: str, agent_version: str
    ) -> dict[str, Any]:
        resp = self._client.post(
            "/devices/register",
            headers=self._headers(),
            json={
                "device_key": device_key,
                "hostname": hostname,
                "os_info": os_info,
                "agent_version": agent_version,
            },
        )
        if resp.status_code not in (200, 201):
            raise AgentAPIError(f"Device registration failed: {resp.text}", resp.status_code)
        return resp.json()

    def send_heartbeat(self, device_key: str) -> None:
        resp = self._client.post(
            "/devices/heartbeat",
            headers=self._headers(),
            params={"device_key": device_key},
        )
        if resp.status_code not in (200, 204):
            raise AgentAPIError(f"Heartbeat failed: {resp.text}", resp.status_code)

    def fetch_active_manifest(self) -> dict[str, Any] | None:
        """Fetch active assignment manifest for the current annotator."""
        resp = self._client.get(
            "/assignments/my/active",
            headers=self._headers(),
        )
        if resp.status_code == 404:
            return None
        if resp.status_code != 200:
            raise AgentAPIError(f"Fetch manifest failed: {resp.text}", resp.status_code)
        return resp.json()

    def submit_annotation(
        self,
        assignment_id: int,
        item_id: int,
        generation: int,
        disposition: str,
        json_payload: str | None,
        idempotency_key: str | None = None,
        device_id: int | None = None,
    ) -> dict[str, Any]:
        """Submit annotation or background negative declaration with fencing token."""
        req_data = {
            "assignment_id": assignment_id,
            "item_id": item_id,
            "generation": generation,
            "disposition": disposition,
            "json_payload": json_payload,
            "idempotency_key": idempotency_key,
            "device_id": device_id,
        }
        resp = self._client.post(
            "/submissions",
            headers=self._headers(),
            json=req_data,
        )
        if resp.status_code == 409:
            raise StaleLeaseError(resp.json().get("detail", "Stale lease generation"), 409)
        if resp.status_code != 201:
            raise AgentAPIError(f"Submission failed: {resp.text}", resp.status_code)
        return resp.json()
