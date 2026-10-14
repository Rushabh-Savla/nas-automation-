# TARGET_ARCHITECTURE.md — Proposed System Architecture

Generated: 2026-10-14 | Phase: 0 (Design) | Status: DRAFT — not yet implemented

---

## 1. Principles

1. PostgreSQL is the sole authority for assignment ownership. Local SQLite is a
   durable recovery cache only.
2. All state-changing operations are authorized by the backend API.
3. The existing rclone/SFTP transfer layer is reused, not replaced.
4. The existing X-AnyLabeling application, local workspace convention (ROOT/current),
   and annotation format are preserved.
5. Start with a modular monolith. No unnecessary infrastructure.
6. The system must recover correctly from PC crash, server restart, NAS outage.
7. Every important state change is auditable.

---

## 2. Component Overview

`
                    ┌──────────────────────────────────────┐
                    │          Central Server               │
                    │                                      │
   Browser ─────── │ ► Management Frontend (React/Vite)   │
                    │   ► Central API (FastAPI/Python)     │
                    │   ► Assignment Coordinator           │
                    │   ► Sync Worker (background)         │
                    │   ► PostgreSQL (central DB)          │
                    └──────────────┬───────────────────────┘
                                   │ HTTPS / REST + SSE
              ┌────────────────────┼─────────────────────┐
              │                    │                     │
    Annotator PC 1       Annotator PC 2         Annotator PC N
    ┌──────────────┐   ┌──────────────┐       ┌──────────────┐
    │ Local Agent  │   │ Local Agent  │       │ Local Agent  │
    │ (Python)     │   │ (Python)     │       │ (Python)     │
    │ local SQLite │   │ local SQLite │       │ local SQLite │
    │ rclone/SFTP  │   │ rclone/SFTP  │       │ rclone/SFTP  │
    │ X-AnyLabeling│   │ X-AnyLabeling│       │ X-AnyLabeling│
    └──────┬───────┘   └──────┬───────┘       └──────┬───────┘
           │                  │                      │
           └──────────────────┴──────────────────────┘
                              │
                         ┌────▼────┐
                         │   NAS   │
                         │(rclone/ │
                         │ SFTP)   │
                         └─────────┘
`

---

## 3. A. Management Frontend

Tech: React + TypeScript + Vite + Tailwind CSS + TanStack Query

Pages / Features:
- Login page (JWT or secure cookie session)
- Master dashboard: catalog stats, assignment states, device health, NAS status
- User management: create, edit, disable users; assign roles
- Dataset management: dataset catalog, revisions, image browser
- Assignment management: exact range + automatic batch allocation
- Assignment history, pause/cancel/reassign
- Conflict management: inspect affected images, safe resolution options
- Review queue (when reviewer role enabled)
- Audit log viewer
- System health and settings

Live updates via Server-Sent Events (SSE) for dashboard metrics.

---

## 4. B. Central API

Tech: FastAPI + Pydantic + SQLAlchemy + Alembic + Uvicorn

Structure:
  backend/
    app/
      api/v1/          -- route handlers (thin)
      core/            -- config, database, security helpers
      models/          -- SQLAlchemy ORM models
      schemas/         -- Pydantic request/response schemas
      services/        -- business logic (assignment, catalog, sync, auth)
      repositories/    -- DB query layer
      workers/         -- background job worker
      security/        -- auth, tokens, RBAC
    migrations/        -- Alembic migration files
    tests/             -- pytest

Key API groups:
  /api/v1/auth/           -- login, logout, refresh
  /api/v1/users/          -- CRUD, roles, sessions
  /api/v1/devices/        -- registration, heartbeat
  /api/v1/datasets/       -- dataset management
  /api/v1/catalogs/       -- revisions, image queries
  /api/v1/assignments/    -- create, query, cancel, reassign
  /api/v1/tasks/          -- image-level state transitions
  /api/v1/submissions/    -- submit, validate, publish
  /api/v1/conflicts/      -- inspect and resolve
  /api/v1/audit/          -- audit log queries
  /api/v1/dashboard/      -- aggregated stats (SSE endpoint)
  /api/v1/health/         -- health and readiness

---

## 5. C. Assignment Coordinator

Responsibility: atomic assignment reservation

Key rules:
- Two concurrent requests for overlapping images: only one succeeds.
- Uses PostgreSQL transactions + partial unique index on active ownership.
- FOR UPDATE SKIP LOCKED for automatic batch queue allocation.
- Never assigns to a disabled user or an image already actively owned.
- Rejects partial range by default (configurable partial-allocation policy).
- Every assignment gets a server-issued ownership generation token.
- Historical assignment records preserved on reassignment.

---

## 6. D. Synchronization Worker

Responsibility: NAS file operations and publication

Operations (in order):
1. Discover source files from submission record
2. Validate local annotation JSON (schema, class list, bbox bounds)
3. Generate unique submission ID and staging path on NAS
4. Upload to staging path via rclone (reusing existing transfer logic)
5. Verify uploaded content (size or hash)
6. Check ownership generation token -- reject stale sessions
7. Atomic-safe move to canonical NAS path (advisory lock or single-writer design)
8. Record publication in PostgreSQL
9. Confirm completion to agent
10. Clean up according to retention policy

Uses PostgreSQL-backed job queue (no Redis). Jobs are durable -- worker restart
discovers and resumes pending jobs from the database.

---

## 7. E. Local Agent

Responsibility: per-PC workflow management

The agent replaces the existing manager.py's role as the assignment engine, but
preserves its file management, rclone integration, and X-AnyLabeling launcher.

Agent responsibilities:
- Authenticate with central backend (JWT, device ID)
- Fetch authorized assignment manifests from API (not from local DB)
- Download assigned images via rclone (reuse existing download() logic)
- Prepare local workspace (ROOT/batches/batch_NNNNNN, ROOT/current symlink)
- Launch X-AnyLabeling via existing launcher convention
- Monitor annotation changes (filesystem events + periodic reconciliation)
- Maintain durable local SQLite state (local cache, NOT assignment authority)
- Maintain upload outbox with retry
- Report progress and heartbeat to backend
- Handle NAS outage: keep local work, retry upload when NAS returns
- Handle PC restart: recover from local SQLite + reconcile with backend
- Reject instructions with invalid ownership generation tokens

Agent does NOT:
- Allocate images independently
- Change canonical assignment ownership
- Trust server-provided shell commands (only structured API responses)

---

## 8. F. NAS Storage

Structure preserved from existing project:
  REMOTE:DATASET/                    -- source images (read-only from annotation)
  REMOTE:DATASET/                    -- annotation JSONs published here
  REMOTE:DATASET/.staging/           -- upload staging area (new)

The .staging/ directory is used for safe multi-user uploads:
- Each submission uploaded to .staging/SUBMISSION_ID/
- After verification and ownership check, published to canonical path
- Single sync worker controls publication (prevents concurrent overwrites)

---

## 9. Database Overview (PostgreSQL)

Core entities (see DATA_MODEL.md for full schema):
- users, roles, sessions
- devices (one per annotator PC, registered by agent)
- datasets, dataset_revisions, images (stable catalog)
- assignments, assignment_items (ownership records)
- task_events (image-level state transitions)
- annotation_versions, submissions (publication records)
- sync_jobs (durable job queue)
- reviews (optional reviewer workflow)
- audit_events (complete audit trail)
- system_settings (admin configuration)

Critical integrity rules:
- Unique active ownership per image (partial unique index or reservation table)
- Foreign keys enforced
- UTC timestamps throughout
- Idempotency keys for retry-safe operations

---

## 10. Security Model

- HTTPS for all API communication (Caddy reverse proxy)
- Argon2id password hashing
- JWT or HTTP-only SameSite secure session cookies
- CSRF protection for browser sessions
- Rate limiting on /api/v1/auth/
- Role-based authorization on every endpoint (MASTER, ANNOTATOR, REVIEWER)
- Device identity tokens (signed, revocable)
- PostgreSQL on internal/localhost only -- not exposed publicly
- NAS credentials in backend .env only (never in frontend code or logs)
- Audit log for all security-sensitive events
- Safe error responses (no stack traces or secrets to client)

---

## 11. Deployment

Initial deployment (modular monolith):
- Ubuntu Server 22.04 LTS
- Docker Compose: backend + PostgreSQL + Caddy
- Persistent volume for PostgreSQL data
- systemd on annotator PCs for local agent
- Environment-based configuration with .env files (restricted permissions)

Not included in v1:
- Redis (not needed; PostgreSQL-backed job queue is sufficient)
- Kubernetes
- MinIO
- Separate identity server

---

## 12. Key Design Decisions

| Decision | Rationale |
|---|---|
| PostgreSQL as assignment authority | Atomic transactions, partial unique indexes, row locking |
| Local SQLite as recovery cache only | Preserves existing durable local state pattern |
| Reuse rclone for all NAS operations | Proven working; avoid a second transfer mechanism |
| Staging path on NAS for uploads | Safe concurrent-upload design; prevents silent overwrites |
| FastAPI + SQLAlchemy | Mature, typed, well-tested Python ecosystem |
| React + TanStack Query | Handles server-state caching, loading, error, retry states |
| SSE for live dashboard | Simpler than WebSocket; sufficient for dashboard metrics |
| Single sync worker per canonical NAS path | Prevents concurrent publication conflicts |
| Ownership generation token | Fences stale agents after reassignment |
| Modular monolith (not microservices) | Appropriate for team size; avoid unnecessary complexity |
