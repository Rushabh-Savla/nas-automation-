"""
Local Agent orchestration worker.
Coordinates API registration, manifest sync, file watching, and durable outbox delivery.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from agent.src.api_client import CentralAPIClient, StaleLeaseError
from agent.src.config import AgentConfig
from agent.src.launcher import WorkspaceLauncher
from agent.src.storage import LocalStorage
from agent.src.watcher import WorkspaceWatcher

log = logging.getLogger("agent.worker")


class AgentWorker:
    def __init__(self, config: AgentConfig):
        self.config = config
        self.storage = LocalStorage(config.state_db_path)
        self.client = CentralAPIClient(
            base_url=config.api_base_url,
            token=config.token,
        )
        self.launcher = WorkspaceLauncher(
            root_dir=config.root_dir,
            batches_dir=config.batches_dir,
            current_symlink=config.current_symlink,
        )
        self.watcher = WorkspaceWatcher(
            workspace_dir=config.current_symlink,
            storage=self.storage,
            stable_seconds=config.annotation_stable_seconds,
        )
        self.last_heartbeat_at: float = 0.0
        self.device_registered: bool = False
        self.is_running: bool = False

    def ensure_authenticated(self) -> None:
        if not self.client.token:
            log.info("Authenticating with central backend as '%s'...", self.config.username)
            self.client.login(self.config.username, self.config.password)

        if not self.device_registered:
            log.info("Registering device key '%s'...", self.config.device_key)
            self.client.register_device(
                device_key=self.config.device_key,
                hostname=self.config.hostname,
                os_info=self.config.os_info,
                agent_version="2.0.0",
            )
            self.device_registered = True

    def sync_manifest(self) -> dict[str, Any] | None:
        """Fetch active manifest from server and reconcile local workspace."""
        manifest = self.client.fetch_active_manifest()
        if not manifest:
            log.info("No active assignment currently allocated to this user.")
            return None

        cached = self.storage.get_manifest()
        if not cached or cached["assignment_id"] != manifest["assignment_id"] or cached["generation"] != manifest["generation"]:
            log.info(
                "New active assignment received: #%d (generation %d). Setting up local batch...",
                manifest["assignment_id"],
                manifest["generation"],
            )
            self.storage.save_manifest(manifest)
            self.launcher.prepare_workspace_batch(manifest["assignment_id"])

        return manifest

    def flush_outbox(self, max_items: int = 10) -> int:
        """
        Deliver pending outbox items to central API.
        Handles lease generation fencing (stops retrying stale leases).
        """
        pending = self.storage.get_pending_outbox_items(limit=max_items)
        sent_count = 0

        for item in pending:
            outbox_id = item["id"]
            try:
                self.client.submit_annotation(
                    assignment_id=item["assignment_id"],
                    item_id=item["item_id"],
                    generation=item["generation"],
                    disposition=item["disposition"],
                    json_payload=item["json_payload"],
                    idempotency_key=item["idempotency_key"],
                )
                self.storage.mark_outbox_sent(outbox_id)
                sent_count += 1
                log.info("Successfully submitted item #%d to central backend.", item["item_id"])
            except StaleLeaseError as err:
                log.warning(
                    "FENCING ALERT: Outbox item #%d rejected by server (Stale Lease Generation): %s. "
                    "Halting submission for this item.",
                    outbox_id,
                    err,
                )
                self.storage.mark_outbox_failed(outbox_id, error=str(err), is_fenced=True)
            except Exception as err:
                log.error("Failed to submit outbox item #%d: %s", outbox_id, err)
                self.storage.mark_outbox_failed(outbox_id, error=str(err), is_fenced=False)

        return sent_count

    def step(self) -> None:
        """Execute one complete cycle of the agent worker."""
        now = time.time()
        try:
            self.ensure_authenticated()

            # Heartbeat
            if (now - self.last_heartbeat_at) >= self.config.heartbeat_interval_seconds:
                self.client.send_heartbeat(self.config.device_key)
                self.last_heartbeat_at = now

            # Sync manifest
            self.sync_manifest()

            # Scan workspace
            if self.config.current_symlink.exists():
                self.watcher.scan_and_reconcile()

            # Flush outbox
            self.flush_outbox()

        except Exception as err:
            log.warning("Agent worker cycle error (will retry next cycle): %s", err)

    def run_loop(self) -> None:
        """Continuous execution loop."""
        self.is_running = True
        log.info("Local agent worker started. Polling every %ds...", self.config.poll_interval_seconds)
        while self.is_running:
            self.step()
            time.sleep(self.config.poll_interval_seconds)

    def stop(self) -> None:
        self.is_running = False
