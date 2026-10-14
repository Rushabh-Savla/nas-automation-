"""
Local SQLite durable storage for offline resilience, manifest caching, and upload outbox.
"""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any


class LocalStorage:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_db(self) -> None:
        with self._get_conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS local_manifest (
                    assignment_id INTEGER PRIMARY KEY,
                    dataset_id INTEGER NOT NULL,
                    dataset_name TEXT NOT NULL,
                    nas_root_path TEXT NOT NULL,
                    generation INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS manifest_items (
                    image_id INTEGER PRIMARY KEY,
                    assignment_id INTEGER NOT NULL,
                    catalog_position INTEGER NOT NULL,
                    relative_path TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    file_size INTEGER,
                    sha256 TEXT,
                    item_status TEXT NOT NULL,
                    disposition TEXT NOT NULL,
                    FOREIGN KEY(assignment_id) REFERENCES local_manifest(assignment_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS local_outbox (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    assignment_id INTEGER NOT NULL,
                    item_id INTEGER NOT NULL,
                    generation INTEGER NOT NULL,
                    disposition TEXT NOT NULL,
                    json_payload TEXT,
                    idempotency_key TEXT UNIQUE NOT NULL,
                    status TEXT NOT NULL DEFAULT 'PENDING',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_outbox_status ON local_outbox(status);

                CREATE TABLE IF NOT EXISTS file_stability (
                    filepath TEXT PRIMARY KEY,
                    file_size INTEGER NOT NULL,
                    mtime REAL NOT NULL,
                    first_seen_stable_at REAL NOT NULL,
                    is_stable INTEGER NOT NULL DEFAULT 0
                );
            """)

    def save_manifest(self, manifest: dict[str, Any]) -> None:
        """Atomically persist or replace assignment manifest."""
        now = time.time()
        with self._get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute("DELETE FROM manifest_items;")
            conn.execute("DELETE FROM local_manifest;")
            conn.execute(
                """
                INSERT INTO local_manifest (assignment_id, dataset_id, dataset_name, nas_root_path, generation, status, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    manifest["assignment_id"],
                    manifest["dataset_id"],
                    manifest["dataset_name"],
                    manifest["nas_root_path"],
                    manifest["generation"],
                    manifest["status"],
                    now,
                ),
            )
            for item in manifest.get("items", []):
                conn.execute(
                    """
                    INSERT INTO manifest_items (image_id, assignment_id, catalog_position, relative_path, filename, file_size, sha256, item_status, disposition)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        item["image_id"],
                        manifest["assignment_id"],
                        item["catalog_position"],
                        item["relative_path"],
                        item["filename"],
                        item.get("file_size"),
                        item.get("sha256"),
                        item["item_status"],
                        item.get("disposition", "UNSPECIFIED"),
                    ),
                )
            conn.commit()

    def get_manifest(self) -> dict[str, Any] | None:
        with self._get_conn() as conn:
            cur = conn.execute("SELECT * FROM local_manifest LIMIT 1;")
            m_row = cur.fetchone()
            if not m_row:
                return None
            res = dict(m_row)
            items_cur = conn.execute(
                "SELECT * FROM manifest_items ORDER BY catalog_position ASC;"
            )
            res["items"] = [dict(r) for r in items_cur.fetchall()]
            return res

    def enqueue_submission(
        self,
        assignment_id: int,
        item_id: int,
        generation: int,
        disposition: str,
        json_payload: str | None,
        idempotency_key: str,
    ) -> int:
        """Enqueue or update an outbox item."""
        now = time.time()
        with self._get_conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO local_outbox (assignment_id, item_id, generation, disposition, json_payload, idempotency_key, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'PENDING', ?, ?)
                ON CONFLICT(idempotency_key) DO UPDATE SET
                    disposition=excluded.disposition,
                    json_payload=excluded.json_payload,
                    status='PENDING',
                    updated_at=excluded.updated_at
                RETURNING id;
                """,
                (assignment_id, item_id, generation, disposition, json_payload, idempotency_key, now, now),
            )
            row = cur.fetchone()
            conn.commit()
            return row[0]

    def get_pending_outbox_items(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._get_conn() as conn:
            cur = conn.execute(
                """
                SELECT * FROM local_outbox
                WHERE status IN ('PENDING', 'RETRY')
                ORDER BY id ASC LIMIT ?;
                """,
                (limit,),
            )
            return [dict(r) for r in cur.fetchall()]

    def mark_outbox_sent(self, outbox_id: int) -> None:
        with self._get_conn() as conn:
            conn.execute(
                "UPDATE local_outbox SET status='SENT', updated_at=? WHERE id=?;",
                (time.time(), outbox_id),
            )
            conn.commit()

    def mark_outbox_failed(self, outbox_id: int, error: str, is_fenced: bool = False) -> None:
        new_status = "FENCED" if is_fenced else "RETRY"
        with self._get_conn() as conn:
            conn.execute(
                """
                UPDATE local_outbox
                SET status=?, attempts=attempts+1, last_error=?, updated_at=?
                WHERE id=?;
                """,
                (new_status, error, time.time(), outbox_id),
            )
            conn.commit()

    def check_and_update_file_stability(
        self, filepath: str, current_size: int, current_mtime: float, stable_seconds: int
    ) -> bool:
        """
        Debounce file modifications. Returns True only when file size and mtime
        have remained unchanged for at least stable_seconds.
        """
        now = time.time()
        with self._get_conn() as conn:
            cur = conn.execute(
                "SELECT file_size, mtime, first_seen_stable_at, is_stable FROM file_stability WHERE filepath=?;",
                (filepath,),
            )
            row = cur.fetchone()
            if not row:
                init_stable = 1 if stable_seconds <= 0 else 0
                conn.execute(
                    """
                    INSERT INTO file_stability (filepath, file_size, mtime, first_seen_stable_at, is_stable)
                    VALUES (?, ?, ?, ?, ?);
                    """,
                    (filepath, current_size, current_mtime, now, init_stable),
                )
                conn.commit()
                return bool(init_stable)

            prev_size = row["file_size"]
            prev_mtime = row["mtime"]
            first_seen = row["first_seen_stable_at"]
            is_stable = bool(row["is_stable"])

            if prev_size != current_size or prev_mtime != current_mtime:
                # File changed - reset timer
                conn.execute(
                    """
                    UPDATE file_stability
                    SET file_size=?, mtime=?, first_seen_stable_at=?, is_stable=0
                    WHERE filepath=?;
                    """,
                    (current_size, current_mtime, now, filepath),
                )
                conn.commit()
                return False

            if not is_stable and (now - first_seen) >= stable_seconds:
                # Stable threshold passed
                conn.execute(
                    "UPDATE file_stability SET is_stable=1 WHERE filepath=?;",
                    (filepath,),
                )
                conn.commit()
                return True

            return is_stable
