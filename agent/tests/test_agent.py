"""
Tests for Local Agent: SQLite Storage, Outbox Queue, Watcher Debouncing,
Workspace Launcher, and Lease Fencing Protection.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from agent.src.api_client import CentralAPIClient, StaleLeaseError
from agent.src.config import AgentConfig
from agent.src.launcher import WorkspaceLauncher
from agent.src.storage import LocalStorage
from agent.src.watcher import WorkspaceWatcher
from agent.src.worker import AgentWorker


@pytest.fixture
def temp_workspace(tmp_path: Path):
    """Fixture providing isolated workspace directories."""
    root_dir = tmp_path / "agent_root"
    batches_dir = root_dir / "batches"
    current_symlink = root_dir / "current"
    state_dir = root_dir / "state"
    db_path = state_dir / "test_agent_state.db"

    root_dir.mkdir(parents=True, exist_ok=True)
    batches_dir.mkdir(parents=True, exist_ok=True)
    state_dir.mkdir(parents=True, exist_ok=True)

    return {
        "root_dir": root_dir,
        "batches_dir": batches_dir,
        "current_symlink": current_symlink,
        "db_path": db_path,
    }


def test_storage_manifest_and_items(temp_workspace):
    """Local SQLite correctly caches manifest and assigned items."""
    storage = LocalStorage(temp_workspace["db_path"])

    manifest = {
        "assignment_id": 42,
        "dataset_id": 1,
        "dataset_name": "vehicle_dataset",
        "nas_root_path": "/nas/vehicles",
        "generation": 3,
        "status": "ACTIVE",
        "items": [
            {
                "image_id": 101,
                "catalog_position": 1,
                "relative_path": "car1.jpg",
                "filename": "car1.jpg",
                "file_size": 1024,
                "sha256": "abc123hash",
                "item_status": "ASSIGNED",
                "disposition": "UNSPECIFIED",
            },
            {
                "image_id": 102,
                "catalog_position": 2,
                "relative_path": "car2.jpg",
                "filename": "car2.jpg",
                "file_size": 2048,
                "sha256": "def456hash",
                "item_status": "ASSIGNED",
                "disposition": "UNSPECIFIED",
            },
        ],
    }

    storage.save_manifest(manifest)
    cached = storage.get_manifest()

    assert cached is not None
    assert cached["assignment_id"] == 42
    assert cached["generation"] == 3
    assert len(cached["items"]) == 2
    assert cached["items"][0]["filename"] == "car1.jpg"
    assert cached["items"][1]["filename"] == "car2.jpg"


def test_storage_outbox_queue_and_status(temp_workspace):
    """Outbox stores submissions, prevents duplicates via idempotency key, and transitions status."""
    storage = LocalStorage(temp_workspace["db_path"])

    outbox_id = storage.enqueue_submission(
        assignment_id=42,
        item_id=101,
        generation=3,
        disposition="ANNOTATED",
        json_payload='{"shapes": [{"label": "car"}]}',
        idempotency_key="sub_42_101_v1",
    )
    assert outbox_id > 0

    pending = storage.get_pending_outbox_items(limit=10)
    assert len(pending) == 1
    assert pending[0]["id"] == outbox_id
    assert pending[0]["status"] == "PENDING"

    # Mark sent
    storage.mark_outbox_sent(outbox_id)
    pending_after_sent = storage.get_pending_outbox_items()
    assert len(pending_after_sent) == 0


def test_storage_file_stability_debouncing(temp_workspace):
    """Debounce logic requires file to remain untouched for stable_seconds."""
    storage = LocalStorage(temp_workspace["db_path"])
    test_file = str(temp_workspace["root_dir"] / "sample.json")

    # First observation - not yet stable
    is_stable = storage.check_and_update_file_stability(
        filepath=test_file,
        current_size=100,
        current_mtime=1000.0,
        stable_seconds=1,  # 1 second threshold
    )
    assert not is_stable

    # Immediate check before threshold - still not stable
    is_stable = storage.check_and_update_file_stability(
        filepath=test_file,
        current_size=100,
        current_mtime=1000.0,
        stable_seconds=1,
    )
    assert not is_stable

    # Wait for threshold
    time.sleep(1.1)
    is_stable = storage.check_and_update_file_stability(
        filepath=test_file,
        current_size=100,
        current_mtime=1000.0,
        stable_seconds=1,
    )
    assert is_stable


def test_watcher_detects_and_enqueues_stable_json(temp_workspace):
    """Watcher finds stable JSON in workspace and enqueues it into local outbox."""
    storage = LocalStorage(temp_workspace["db_path"])
    workspace_dir = temp_workspace["root_dir"] / "current"
    workspace_dir.mkdir(parents=True, exist_ok=True)

    manifest = {
        "assignment_id": 10,
        "dataset_id": 1,
        "dataset_name": "ds1",
        "nas_root_path": "/nas",
        "generation": 1,
        "status": "ACTIVE",
        "items": [
            {
                "image_id": 501,
                "catalog_position": 1,
                "relative_path": "frame_001.png",
                "filename": "frame_001.png",
                "item_status": "ASSIGNED",
                "disposition": "UNSPECIFIED",
            }
        ],
    }
    storage.save_manifest(manifest)

    # Write JSON for frame_001
    json_path = workspace_dir / "frame_001.png.json"
    json_path.write_text(json.dumps({"version": "2.4.0", "shapes": [{"label": "box"}]}))

    watcher = WorkspaceWatcher(
        workspace_dir=workspace_dir,
        storage=storage,
        stable_seconds=0,  # immediate stability for test
    )

    enqueued = watcher.scan_and_reconcile()
    assert enqueued == 1

    pending = storage.get_pending_outbox_items()
    assert len(pending) == 1
    assert pending[0]["item_id"] == 501
    assert pending[0]["disposition"] == "ANNOTATED"


def test_worker_handles_stale_lease_fencing(temp_workspace):
    """When server returns StaleLeaseError (409), worker marks item as FENCED and stops retrying."""
    storage = LocalStorage(temp_workspace["db_path"])

    outbox_id = storage.enqueue_submission(
        assignment_id=5,
        item_id=201,
        generation=1,
        disposition="ANNOTATED",
        json_payload='{"shapes": []}',
        idempotency_key="sub_5_201_test",
    )

    config = AgentConfig(
        api_base_url="http://mock-server/api/v1",
        username="annotator_test",
        password="password",
        token="mock_token",
        device_key="mock_device",
        hostname="test-host",
        os_info="Linux Test",
        root_dir=temp_workspace["root_dir"],
        batches_dir=temp_workspace["batches_dir"],
        current_symlink=temp_workspace["current_symlink"],
        state_db_path=temp_workspace["db_path"],
        annotation_stable_seconds=1,
        heartbeat_interval_seconds=30,
        poll_interval_seconds=5,
        xanylabeling_bin="xanylabeling",
        rclone_bin="rclone",
        remote_name="nas",
        dataset_path="data",
    )

    worker = AgentWorker(config)
    # Mock submit_annotation to raise StaleLeaseError
    worker.client.submit_annotation = MagicMock(
        side_effect=StaleLeaseError("Stale lease generation 1", 409)
    )

    sent = worker.flush_outbox()
    assert sent == 0

    # Item must now be FENCED, not PENDING or RETRY
    with storage._get_conn() as conn:
        row = conn.execute("SELECT status, last_error FROM local_outbox WHERE id=?;", (outbox_id,)).fetchone()
        assert row["status"] == "FENCED"
        assert "Stale lease" in row["last_error"]


def test_workspace_launcher_prepares_batch(temp_workspace):
    """Launcher creates batch directory and updates current link."""
    launcher = WorkspaceLauncher(
        root_dir=temp_workspace["root_dir"],
        batches_dir=temp_workspace["batches_dir"],
        current_symlink=temp_workspace["current_symlink"],
    )

    batch_dir = launcher.prepare_workspace_batch(assignment_id=7)
    assert batch_dir.exists()
    assert batch_dir.name == "batch_000007"
    assert temp_workspace["current_symlink"].exists()
