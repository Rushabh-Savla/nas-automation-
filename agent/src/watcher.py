"""
Filesystem monitor and change detector for active annotation workspace.
Debounces file writes to avoid reading while X-AnyLabeling is writing.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent.src.storage import LocalStorage


class WorkspaceWatcher:
    def __init__(self, workspace_dir: Path, storage: LocalStorage, stable_seconds: int = 15):
        self.workspace_dir = workspace_dir
        self.storage = storage
        self.stable_seconds = stable_seconds

    def scan_and_reconcile(self) -> int:
        """
        Scan workspace directory for annotation JSON files corresponding to assigned images.
        Debounces in-progress writes. Enqueues stable, valid JSON files into local outbox.
        Returns count of newly enqueued or updated submissions.
        """
        manifest = self.storage.get_manifest()
        if not manifest:
            return 0

        assignment_id = manifest["assignment_id"]
        generation = manifest["generation"]
        enqueued_count = 0

        for item in manifest.get("items", []):
            rel_path = item["relative_path"]
            filename = item["filename"]
            item_id = item["image_id"]

            # Locate json file either alongside image or matching basename.json
            base_name = Path(filename).stem
            candidate_paths = [
                self.workspace_dir / f"{filename}.json",
                self.workspace_dir / f"{base_name}.json",
                self.workspace_dir / f"{rel_path}.json",
            ]

            json_file: Path | None = None
            for p in candidate_paths:
                if p.is_file():
                    json_file = p
                    break

            if not json_file:
                continue

            try:
                stat = json_file.stat()
                file_size = stat.st_size
                mtime = stat.st_mtime
            except OSError:
                continue

            # Check if file has finished writing
            is_stable = self.storage.check_and_update_file_stability(
                filepath=str(json_file.resolve()),
                current_size=file_size,
                current_mtime=mtime,
                stable_seconds=self.stable_seconds,
            )

            if not is_stable:
                continue

            try:
                content = json_file.read_text(encoding="utf-8")
                # Basic sanity check
                data = json.loads(content)
                if not isinstance(data, dict):
                    continue
            except (json.JSONDecodeError, OSError):
                continue

            # Idempotency key per file version/mtime
            idempotency_key = f"sub_{assignment_id}_{item_id}_mtime_{int(mtime)}"
            self.storage.enqueue_submission(
                assignment_id=assignment_id,
                item_id=item_id,
                generation=generation,
                disposition="ANNOTATED",
                json_payload=content,
                idempotency_key=idempotency_key,
            )
            enqueued_count += 1

        return enqueued_count
