# PROJECT_AUDIT.md — Existing Architecture, Behaviour, Dependencies, Risks

Generated: 2026-10-14 | Auditor: Antigravity | Version: 1.1.0 (git: 54f0951)

---

## 1. High-Level Summary

The project is a **single-PC batch annotation automation system** for one annotator.
It bridges a Synology/SFTP NAS (accessed via rclone) and X-AnyLabeling.

Workflow:
1. Catalogs remote images into local SQLite (state.db).
2. Selects next batch via WORKER_INDEX / WORKER_COUNT modulo arithmetic.
3. Downloads batch to ROOT/batches/batch_NNNNNN; symlinks ROOT/current.
4. Annotator opens X-AnyLabeling on ROOT/current.
5. systemd timer (every minute) runs manager.py step in background.
6. On annotation done + app close: uploads JSON files, verifies, deletes local batch.
7. Repeats until catalog exhausted.

Two commits in git history. No CI, no Docker, no PostgreSQL, no multi-user backend.

---

## 2. File Inventory

| File / Path | Purpose |
|---|---|
| config.env | Single authoritative configuration file |
| scripts/manager.py | Core Python engine (1213 lines, all business logic) |
| scripts/common.sh | Shared shell variables and helpers |
| scripts/install.sh | systemd timer installation |
| scripts/start_annotation.sh | Interactive annotation workflow launcher |
| scripts/manager.sh | Thin wrapper: python3 manager.py |
| scripts/health.sh | NAS ping via rclone lsf --max-depth 1 |
| scripts/test.sh | Shell syntax check + Python test runner |
| scripts/uninstall.sh | systemd timer removal |
| desktop_app.py | Tkinter GUI wrapping manager scripts |
| docs/WORKFLOW.md | State-machine diagram and workflow notes |
| tests/test_manager.py | 3 integration tests (fake rclone, temp SQLite) |
| tests/test_desktop_app.py | 4 unit tests for GUI helpers |
| state/state.db | Live SQLite database (593 KiB, active batch present) |
| state/manager.lock | flock-based single-instance guard |
| batches/batch_000001/ | Active batch: 14 files (JPEG + JSON + batch.id) |
| backups/batch_000001/ | Backup copy of batch annotations |

---

## 3. SQLite Schema (state.db)

### meta
- key TEXT PK, value TEXT
- Well-known keys: current_batch, config_key, catalog_created, done, last_manager_run, app_closed_batch

### catalog
- seq INTEGER PK (zero-based, alphabetically sorted)
- path TEXT UNIQUE (relative NAS path)
- size INTEGER, ann TEXT, annexists INTEGER, assigned INTEGER (0=available,1=active,2=done)

### batches
- id INTEGER PK AUTOINCREMENT
- state TEXT: DOWNLOADING|ANNOTATING|UPLOAD_PENDING|AWAITING_APPROVAL|REVIEW_REQUIRED|SYNCED|CLEANED|CONFLICT
- expected INTEGER, created/complete_at/uploaded_at/cleaned_at/next_at INTEGER
- attempts INTEGER, error TEXT

### items
- (batch, seq) PK, image TEXT, ann TEXT, annexists INTEGER
- basesize/basetime/basehash (remote baseline), localsize/localtime/localhash (local state)
- backhash TEXT (backup copy hash)
- state TEXT: PENDING|ANNOTATED|UNANNOTATED|INVALID|CONFLICT|SYNCED
- error TEXT

---

## 4. State Machine (Batch Level)

`
DOWNLOADING -> success -> ANNOTATING
             -> failure -> retry -> DOWNLOADING

ANNOTATING -> all annotated + closed -> UPLOAD_PENDING
           -> some unannotated + closed -> AWAITING_APPROVAL
           -> invalid JSON -> REVIEW_REQUIRED

AWAITING_APPROVAL -> yes -> UPLOAD_PENDING
                  -> no -> stays AWAITING_APPROVAL
                  -> reopen -> ANNOTATING

REVIEW_REQUIRED -> reopen -> ANNOTATING

UPLOAD_PENDING -> conflict -> CONFLICT
              -> success -> SYNCED
              -> failure -> retry -> UPLOAD_PENDING

CONFLICT -> resolve -> UPLOAD_PENDING
SYNCED -> cleanup -> CLEANED
CLEANED -> auto next batch -> DOWNLOADING
`

---

## 5. Multi-PC Mechanism (Current) — CRITICAL GAP

WORKER_INDEX/WORKER_COUNT partition catalog by modulo arithmetic:
  SELECT ... WHERE assigned=0 AND (seq % WORKER_COUNT) = WORKER_INDEX

This is a heuristic partition, NOT an atomic locking mechanism.
Two PCs can both see assigned=0 and race to download the same images.
There is no central coordinator, no shared database, no mutual exclusion.
The model works only because each PC writes to its own independent state.db.

---

## 6. rclone / SFTP Transfer Details

- REMOTE=annotation_nas (rclone remote, ~/.config/rclone/rclone.conf)
- DATASET=ai_data_collection/test/new_dataset/n01494475
- TRANSFERS=1, CHECKERS=1, SFTP_CONCURRENCY=1, BANDWIDTH=10M
- RETRIES=3, TIMEOUT=30s, CONNECT_TIMEOUT=10s, TRANSFER_TIMEOUT_SECONDS=1800

Operations:
- Catalog: rclone lsf REMOTE --recursive --files-only --format ps
- Download: rclone copy REMOTE LOCAL --files-from-raw LIST
- Conflict check: rclone lsjson REMOTE --files-from-raw LIST
- Upload: rclone copy LOCAL REMOTE --files-from-raw LIST --ignore-times
- Verify: rclone lsjson REMOTE --files-from-raw LIST + size comparison

---

## 7. X-AnyLabeling Integration

- Launched: xanylabeling ROOT/current (+ virtualenv activation)
- No callbacks/API -- pure filesystem monitoring
- Completion: JSON exists + stable mtime (>= ANNOTATION_STABLE_SECONDS) + valid JSON
- PID: ROOT/state/app.pid; os.kill(pid, 0) to check liveness
- app_closed_batch meta key set by manager close
- GUI hardcodes: source ~/xanylabeling-venv-new/bin/activate

### BLOCKING LICENSING GATE
X-AnyLabeling: "For commercial use, please contact the author."
Commercial clearance not documented. MUST be resolved before production deployment.
Bundled AI model weights (YOLO=AGPL-3.0, SAM=Apache-2.0, etc.) require separate verification.

---

## 8. Existing Tests

| Test | Type | Coverage |
|---|---|---|
| test_full_two_batch_lifecycle | Integration | Full 2-batch flow, fake rclone |
| test_conflict_blocks_upload | Integration | Remote change blocks upload |
| test_unannotated_images_require_confirmation | Integration | AWAITING_APPROVAL flow |
| test_normalize_remote_path_windows_style | Unit | Path normalization |
| test_validate_config_rejects_invalid_local_root | Unit | Config validation |
| test_save_config_round_trip_preserves_unrelated_content | Unit | Config file update |
| test_parse_status_ignores_plain_text_after_json | Unit | JSON extraction |
| test_build_xanylabeling_command_uses_working_directory | Unit | Command builder |

No PostgreSQL tests. No concurrency tests. No network-failure simulation.

---

## 9. Dependencies

| Dependency | License | Notes |
|---|---|---|
| Python 3 stdlib | PSF | sqlite3, hashlib, pathlib, subprocess, fcntl |
| rclone | MIT | External binary, version not pinned |
| X-AnyLabeling | Custom (COMMERCIAL GATE) | Version not documented |
| systemd | LGPL-2.1 | User-mode timers |
| tkinter | PSF | GUI |
| findmnt, flock | GPL-2.0+ | System utilities |
| notify-send | GPL | Optional, desktop notifications |

No requirements.txt. No Docker/container configuration.

---

## 10. Current Risks

| Risk | Severity |
|---|---|
| No multi-user coordination | CRITICAL |
| No central database | CRITICAL |
| No authentication | CRITICAL |
| X-AnyLabeling commercial licensing not cleared | CRITICAL |
| No audit log | HIGH |
| fcntl.flock unreliable on WSL/drvfs | HIGH |
| Virtualenv path hardcoded in GUI | HIGH |
| No version pinning for dependencies | MEDIUM |
| No NAS-side staging on upload | MEDIUM |
| WORKER_INDEX/COUNT race condition | MEDIUM |
| No heartbeat mechanism | MEDIUM |

---

## 11. Reusable Components

Preserve and adapt:
- manager.py readcfg(), dbopen(), backup(), validjson(), inspect()
- manager.py download()/upload() rclone logic
- manager.py conflict() detection
- manager.py approve() / AWAITING_APPROVAL flow
- manager.py cleanbackups()
- state.db WAL + foreign keys settings
- Fake rclone test harness (extend for agent tests)
- common.sh filesystem guard

Redesign:
- WORKER_INDEX/COUNT -> replace with central atomic assignment
- state.db as authority -> local cache only; PostgreSQL owns assignments
- desktop_app.py -> evolve into agent annotator portal
