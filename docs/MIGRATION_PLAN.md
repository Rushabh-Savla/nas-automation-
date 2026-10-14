# MIGRATION_PLAN.md — Staged Migration from Current to Target Architecture

Generated: 2026-10-14 | Phase: 0 (Planning)

---

## Guiding Principles

- Never destroy existing working functionality before the replacement is tested.
- Each phase produces a working, testable checkpoint.
- The existing local workflow (rclone, X-AnyLabeling, local SQLite, backups) continues
  to work throughout the migration.
- No production data is modified during implementation.
- Git checkpoint (tagged commit) before each phase begins.

---

## Phase 0 — Audit and Plan (THIS PHASE)

Status: IN PROGRESS

Deliverables:
- [x] docs/PROJECT_AUDIT.md
- [x] docs/TARGET_ARCHITECTURE.md
- [x] docs/MIGRATION_PLAN.md
- [ ] docs/DATA_MODEL.md
- [ ] docs/TEST_PLAN.md
- [ ] docs/OPERATIONS.md
- [ ] docs/LICENSING.md
- [ ] Git baseline tag: v1.1.0-pre-migration

Actions:
1. Complete all docs listed above.
2. Create Git baseline tag before any code changes.
3. Ensure existing tests pass: bash scripts/test.sh
4. Document the X-AnyLabeling commercial licensing gate as a blocker.

---

## Phase 1 — Central Foundation

Goal: Working central backend with auth, roles, audit log; basic frontend login.

Prerequisites:
- PostgreSQL available (local dev: Docker Compose)
- Python 3.11+ on server
- Node 20+ for frontend build

Steps:
1. Create backend/ directory structure (FastAPI, SQLAlchemy, Alembic)
2. Write initial Alembic migration: users, roles, sessions, devices, audit_events, system_settings
3. Implement authentication (Argon2id, JWT or secure cookie, rate limiting)
4. Implement RBAC middleware (MASTER, ANNOTATOR, REVIEWER roles)
5. Implement audit logging service
6. Implement /api/v1/auth/ endpoints (login, logout, refresh)
7. Implement /api/v1/users/ CRUD endpoints (admin only)
8. Implement /api/v1/devices/ registration and heartbeat
9. Implement /api/v1/health/ endpoint
10. Create frontend/ with Vite + React + Tailwind
11. Implement login page (real JWT/session, no mock data)
12. Implement user management page (MASTER only)
13. Write pytest tests for all auth flows and RBAC rules

Existing code changes: NONE in this phase. Backend is additive.

Checkpoint criteria:
- Tests pass: backend auth + RBAC
- Master can log in, create/disable users, view audit log
- No fake or hardcoded credentials

---

## Phase 2 — Catalog and Assignment Engine

Goal: Stable image identities, exact range + batch allocation, atomic ownership.

Steps:
1. Add Alembic migration: datasets, dataset_revisions, images, assignments,
   assignment_items, task_events
2. Implement CatalogScanner service (replaces manager.py catalog() for central use)
   - Reuse existing rclone lsf + path parsing logic
   - Validate paths, detect duplicates, track revisions
   - Deterministic ordering (alphabetical by path, per existing convention)
3. Implement AssignmentCoordinator service
   - Exact range reservation with PostgreSQL transaction + partial unique index
   - Automatic batch allocation with FOR UPDATE SKIP LOCKED
   - Conflict detection and rejection response
   - Ownership generation token issuance
4. Implement /api/v1/datasets/, /api/v1/catalogs/, /api/v1/assignments/ endpoints
5. Implement assignment management UI (range selector, batch allocator, conflict display)
6. Write concurrency tests (multiple simultaneous requests for overlapping ranges)

Existing code changes: NONE. manager.py continues to work on local machines.
WORKER_INDEX/WORKER_COUNT remains functional for any PC not yet using the agent.

Checkpoint criteria:
- Concurrent assignment test: no image gets two active owners
- Exact range and batch allocation work via API
- Assignment history preserved on reassignment

---

## Phase 3 — Local Agent Integration

Goal: Agent authenticates with backend, fetches authorized assignments, runs
the existing local workflow.

Steps:
1. Create agent/ directory structure as a separate Python package
2. Implement agent authentication (device registration, JWT refresh)
3. Implement manifest fetcher (GET /api/v1/assignments/{id}/manifest)
4. Adapt manager.py download() logic: agent downloads only assigned images
   (ownership token validated by backend before manifest is issued)
5. Adapt manager.py symlink/workspace logic: keep ROOT/current convention
6. Adapt start_annotation.sh or create agent equivalent launcher
7. Implement local SQLite schema for agent (local cache of assignment, items, outbox)
8. Implement file monitor (inotify/watchdog + periodic scan)
9. Implement heartbeat reporter (POST /api/v1/devices/{id}/heartbeat)
10. Implement progress reporter (PATCH /api/v1/tasks/{id})
11. Keep existing backup() logic in agent
12. Keep existing validjson() check before submission

Migration path for existing PCs:
- Install agent alongside existing installation (does not remove manager.py)
- Agent reads from same config.env for local paths and rclone config
- Agent uses central API for assignment instead of local modulo partition
- WORKER_INDEX/COUNT no longer used once agent is active

Checkpoint criteria:
- Agent fetches only its authorized assignment
- Agent downloads correct image set
- X-AnyLabeling launches on correct directory
- Heartbeat visible on master dashboard
- Existing manager.py tests still pass (no regression)

---

## Phase 4 — Synchronization and Recovery

Goal: Durable upload outbox, staging, verification, publication, ownership fencing.

Steps:
1. Add Alembic migration: annotation_versions, submissions, sync_jobs, reviews
2. Implement agent upload outbox (local SQLite, transactional)
3. Implement submission creation (POST /api/v1/submissions/)
4. Implement sync worker (PostgreSQL-backed job queue)
   - Validate annotation JSON (schema, class list, bbox bounds)
   - Upload to staging path: REMOTE:DATASET/.staging/SUBMISSION_ID/
   - Verify upload
   - Check ownership generation token
   - Publish to canonical path
   - Record in PostgreSQL
   - Confirm to agent
5. Implement retry logic (exponential backoff, jitter, configurable limits)
6. Implement NAS outage detection and queue depth reporting
7. Implement ownership fencing: reject stale generation tokens
8. Implement stale device detection (heartbeat age > configurable threshold)
9. Implement reconciliation scan (recover agent after crash)
10. Write failure-simulation tests:
    - NAS unavailable during upload
    - PC crash mid-upload
    - Server restart with pending jobs
    - Stale agent reconnecting after reassignment

Checkpoint criteria:
- NAS outage: upload queued, retried, published when NAS returns
- PC crash: agent resumes same assignment after restart
- Stale agent: cannot overwrite newer canonical annotation
- No interrupted submission recorded as published

---

## Phase 5 — Dashboard and Review

Goal: Complete management UI with real data, live updates, review workflow.

Steps:
1. Implement SSE endpoint (GET /api/v1/dashboard/stream)
2. Implement all dashboard metrics (real backend data, no fake values)
3. Implement conflict management UI (safe resolution options, no generic force-overwrite)
4. Implement annotator portal (assignments, download progress, annotation progress,
   submission status, sync status, background-image declaration)
5. Implement review queue (optional REVIEWER role)
6. Implement audit log viewer (admin only)
7. Implement system health page (backend, DB, NAS, agent heartbeats)
8. Implement report export

Checkpoint criteria:
- Every metric sourced from real backend data
- All loading, error, empty, unauthorized, and offline states handled in UI
- No placeholder buttons or fake progress bars

---

## Phase 6 — Production Hardening

Goal: All tests pass, security review, backup restore tested, documentation complete.

Steps:
1. Run full concurrency test suite (overlapping assignment requests)
2. Run failure-simulation tests (NAS outage, PC crash, server restart, disk full)
3. Security review (auth, RBAC, path traversal, upload validation, secrets)
4. PostgreSQL backup strategy: pg_dump, scheduled, offsite
5. Test backup restore into isolated environment
6. HTTPS configuration (Caddy)
7. Complete docs/OPERATIONS.md (install, upgrade, backup, restore, troubleshoot)
8. Complete docs/LICENSING.md (all dependencies verified)
9. Resolve X-AnyLabeling commercial licensing gate
10. End-to-end acceptance test with 20-image test dataset and 3 test users
11. Git tag: v2.0.0-rc1

Checkpoint criteria: ALL items in Definition of Done (see requirements doc) satisfied.

---

## Breaking Changes and Migration Notes

| Change | Impact | Mitigation |
|---|---|---|
| WORKER_INDEX/COUNT deprecated | Existing scripts still work | Agent mode is opt-in per PC |
| state.db no longer assignment authority | Local state becomes cache only | Agent handles reconciliation |
| NAS .staging/ directory created | Requires NAS write permission to parent | Admin creates staging dir during setup |
| PostgreSQL required on server | New dependency | Docker Compose makes this easy |
| config.env preserved unchanged | No impact | Agent reads same file |
| ROOT/current symlink preserved | No impact | Agent keeps same workspace convention |
| X-AnyLabeling unchanged | No impact | Agent launches same application |

---

## Files That Must NOT Be Modified During Migration

- config.env (active configuration, annotator-specific)
- state/state.db (live database with active batch)
- batches/ (active local batch)
- backups/ (local backup copies)
- scripts/manager.py (keep working for fallback)
- docs/WORKFLOW.md (update only, do not delete)
- All existing test files (keep passing, add new tests)
