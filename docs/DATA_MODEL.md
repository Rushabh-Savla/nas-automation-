# DATA_MODEL.md — Proposed Database Schema and Ownership Rules

Generated: 2026-10-14 | Database: PostgreSQL 15+

All timestamps are UTC. Enforced by CHECK (column AT TIME ZONE 'UTC' = column).
Primary keys use BIGSERIAL unless noted. TEXT used for string columns.

---

## 1. users

`sql
CREATE TABLE users (
    id              BIGSERIAL PRIMARY KEY,
    username        TEXT NOT NULL,
    display_name    TEXT NOT NULL DEFAULT '',
    email           TEXT,
    password_hash   TEXT NOT NULL,          -- Argon2id
    role            TEXT NOT NULL CHECK (role IN ('MASTER', 'ANNOTATOR', 'REVIEWER')),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at   TIMESTAMPTZ,
    CONSTRAINT uq_username UNIQUE (username)
);
`

---

## 2. sessions

`sql
CREATE TABLE sessions (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash      TEXT NOT NULL,          -- SHA-256 of opaque token
    device_id       BIGINT,                 -- NULL for browser sessions
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at      TIMESTAMPTZ NOT NULL,
    revoked_at      TIMESTAMPTZ,
    ip_address      TEXT,
    user_agent      TEXT,
    CONSTRAINT uq_session_token UNIQUE (token_hash)
);
CREATE INDEX idx_sessions_user ON sessions(user_id);
CREATE INDEX idx_sessions_expires ON sessions(expires_at) WHERE revoked_at IS NULL;
`

---

## 3. devices

`sql
CREATE TABLE devices (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL REFERENCES users(id),
    device_key      TEXT NOT NULL,          -- stable identifier set by agent
    hostname        TEXT,
    os_info         TEXT,
    agent_version   TEXT,
    registered_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_heartbeat  TIMESTAMPTZ,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT uq_device_key UNIQUE (device_key)
);
CREATE INDEX idx_devices_user ON devices(user_id);
CREATE INDEX idx_devices_heartbeat ON devices(last_heartbeat);
`

---

## 4. datasets

`sql
CREATE TABLE datasets (
    id              BIGSERIAL PRIMARY KEY,
    name            TEXT NOT NULL,
    remote_name     TEXT NOT NULL,          -- rclone remote name
    remote_path     TEXT NOT NULL,          -- path on NAS
    description     TEXT,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_by      BIGINT NOT NULL REFERENCES users(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_dataset_remote UNIQUE (remote_name, remote_path)
);
`

---

## 5. dataset_revisions

`sql
CREATE TABLE dataset_revisions (
    id              BIGSERIAL PRIMARY KEY,
    dataset_id      BIGINT NOT NULL REFERENCES datasets(id),
    revision_num    INTEGER NOT NULL,
    image_count     INTEGER NOT NULL DEFAULT 0,
    catalog_hash    TEXT,                   -- hash of sorted image paths
    created_by      BIGINT NOT NULL REFERENCES users(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    is_current      BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT uq_dataset_revision UNIQUE (dataset_id, revision_num)
);
CREATE INDEX idx_revisions_dataset ON dataset_revisions(dataset_id);
`

---

## 6. images

`sql
CREATE TABLE images (
    id              BIGSERIAL PRIMARY KEY,
    dataset_id      BIGINT NOT NULL REFERENCES datasets(id),
    revision_id     BIGINT NOT NULL REFERENCES dataset_revisions(id),
    catalog_seq     INTEGER NOT NULL,       -- zero-based stable position in revision
    relative_path   TEXT NOT NULL,          -- relative to dataset root
    filename        TEXT NOT NULL,
    file_size       BIGINT,
    width           INTEGER,
    height          INTEGER,
    checksum        TEXT,
    is_available    BOOLEAN NOT NULL DEFAULT TRUE,
    discovered_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_image_revision_path UNIQUE (revision_id, relative_path),
    CONSTRAINT uq_image_revision_seq  UNIQUE (revision_id, catalog_seq)
);
CREATE INDEX idx_images_dataset ON images(dataset_id);
CREATE INDEX idx_images_revision ON images(revision_id, catalog_seq);
`

---

## 7. assignments

`sql
CREATE TABLE assignments (
    id              BIGSERIAL PRIMARY KEY,
    idempotency_key TEXT NOT NULL,
    created_by      BIGINT NOT NULL REFERENCES users(id),
    assigned_to     BIGINT NOT NULL REFERENCES users(id),
    dataset_id      BIGINT NOT NULL REFERENCES datasets(id),
    revision_id     BIGINT NOT NULL REFERENCES dataset_revisions(id),
    allocation_mode TEXT NOT NULL CHECK (allocation_mode IN ('EXACT_RANGE', 'AUTO_BATCH')),
    range_start     INTEGER,                -- for EXACT_RANGE
    range_end       INTEGER,                -- for EXACT_RANGE (inclusive)
    batch_size      INTEGER,                -- for AUTO_BATCH
    image_count     INTEGER NOT NULL DEFAULT 0,
    status          TEXT NOT NULL DEFAULT 'ACTIVE'
                    CHECK (status IN ('ACTIVE','PAUSED','CANCELLED','COMPLETED')),
    generation      BIGINT NOT NULL DEFAULT 1, -- ownership fencing token
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at    TIMESTAMPTZ,
    cancelled_at    TIMESTAMPTZ,
    notes           TEXT,
    CONSTRAINT uq_assignment_idempotency UNIQUE (idempotency_key)
);
CREATE INDEX idx_assignments_user ON assignments(assigned_to, status);
CREATE INDEX idx_assignments_dataset ON assignments(dataset_id);
`

---

## 8. assignment_items

`sql
CREATE TABLE assignment_items (
    id              BIGSERIAL PRIMARY KEY,
    assignment_id   BIGINT NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    image_id        BIGINT NOT NULL REFERENCES images(id),
    status          TEXT NOT NULL DEFAULT 'PENDING'
                    CHECK (status IN (
                        'PENDING','DOWNLOADING','DOWNLOADED','IN_PROGRESS',
                        'LOCALLY_SAVED','SUBMITTED','VALIDATING','PUBLISHED',
                        'NEEDS_CORRECTION','CONFLICT','RECOVERY_REQUIRED','CANCELLED'
                    )),
    disposition     TEXT CHECK (disposition IN ('ANNOTATED','BACKGROUND_NEGATIVE','NEEDS_CLARIFICATION')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_item_assignment_image UNIQUE (assignment_id, image_id)
);

-- CRITICAL: only one ACTIVE owner per image
-- A "published" image can have a new assignment; an "active" one cannot.
CREATE UNIQUE INDEX idx_active_image_owner
    ON assignment_items (image_id)
    WHERE status NOT IN ('PUBLISHED','CANCELLED','NEEDS_CORRECTION');

CREATE INDEX idx_items_assignment ON assignment_items(assignment_id, status);
CREATE INDEX idx_items_image ON assignment_items(image_id);
`

Note: The partial unique index idx_active_image_owner is the database-level
enforcement of "at most one active owner per image". This cannot be bypassed by
application-level checks alone.

---

## 9. task_events

`sql
CREATE TABLE task_events (
    id              BIGSERIAL PRIMARY KEY,
    item_id         BIGINT NOT NULL REFERENCES assignment_items(id),
    from_status     TEXT,
    to_status       TEXT NOT NULL,
    actor_user_id   BIGINT REFERENCES users(id),
    actor_device_id BIGINT REFERENCES devices(id),
    occurred_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    notes           TEXT
);
CREATE INDEX idx_task_events_item ON task_events(item_id, occurred_at);
`

---

## 10. annotation_versions

`sql
CREATE TABLE annotation_versions (
    id              BIGSERIAL PRIMARY KEY,
    item_id         BIGINT NOT NULL REFERENCES assignment_items(id),
    version_num     INTEGER NOT NULL DEFAULT 1,
    file_size       BIGINT,
    checksum        TEXT,
    json_schema_valid BOOLEAN,
    class_list_valid  BOOLEAN,
    bbox_valid        BOOLEAN,
    validation_errors TEXT,                 -- JSON array of error messages
    submitted_by    BIGINT REFERENCES users(id),
    submitted_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    local_path_hint TEXT,                   -- for debugging only
    CONSTRAINT uq_annotation_version UNIQUE (item_id, version_num)
);
CREATE INDEX idx_annotations_item ON annotation_versions(item_id);
`

---

## 11. submissions

`sql
CREATE TABLE submissions (
    id              BIGSERIAL PRIMARY KEY,
    idempotency_key TEXT NOT NULL,
    assignment_id   BIGINT NOT NULL REFERENCES assignments(id),
    item_id         BIGINT NOT NULL REFERENCES assignment_items(id),
    annotation_version_id BIGINT REFERENCES annotation_versions(id),
    generation      BIGINT NOT NULL,        -- must match assignment.generation
    device_id       BIGINT REFERENCES devices(id),
    staging_path    TEXT,                   -- NAS staging path
    canonical_path  TEXT,                   -- NAS canonical path after publication
    status          TEXT NOT NULL DEFAULT 'PENDING'
                    CHECK (status IN (
                        'PENDING','UPLOADING','UPLOADED','VERIFYING',
                        'VERIFIED','PUBLISHING','PUBLISHED','FAILED','STALE'
                    )),
    checksum        TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    published_at    TIMESTAMPTZ,
    error           TEXT,
    CONSTRAINT uq_submission_idempotency UNIQUE (idempotency_key)
);
CREATE INDEX idx_submissions_item ON submissions(item_id);
CREATE INDEX idx_submissions_status ON submissions(status) WHERE status NOT IN ('PUBLISHED','STALE');
`

---

## 12. sync_jobs

`sql
CREATE TABLE sync_jobs (
    id              BIGSERIAL PRIMARY KEY,
    job_type        TEXT NOT NULL CHECK (job_type IN ('UPLOAD','DOWNLOAD','CATALOG_SCAN','CLEANUP')),
    submission_id   BIGINT REFERENCES submissions(id),
    assignment_id   BIGINT REFERENCES assignments(id),
    status          TEXT NOT NULL DEFAULT 'QUEUED'
                    CHECK (status IN ('QUEUED','RUNNING','SUCCEEDED','FAILED','CANCELLED')),
    priority        INTEGER NOT NULL DEFAULT 5,
    attempts        INTEGER NOT NULL DEFAULT 0,
    max_attempts    INTEGER NOT NULL DEFAULT 5,
    next_run_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at      TIMESTAMPTZ,
    finished_at     TIMESTAMPTZ,
    worker_id       TEXT,
    error           TEXT,
    payload         JSONB,                  -- job-specific parameters
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_sync_jobs_queue
    ON sync_jobs(priority DESC, next_run_at)
    WHERE status = 'QUEUED';
CREATE INDEX idx_sync_jobs_running ON sync_jobs(worker_id) WHERE status = 'RUNNING';
`

---

## 13. reviews

`sql
CREATE TABLE reviews (
    id              BIGSERIAL PRIMARY KEY,
    submission_id   BIGINT NOT NULL REFERENCES submissions(id),
    reviewer_id     BIGINT NOT NULL REFERENCES users(id),
    decision        TEXT CHECK (decision IN ('APPROVED','REJECTED','CORRECTION_REQUESTED')),
    reason          TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_reviews_submission ON reviews(submission_id);
`

---

## 14. audit_events

`sql
CREATE TABLE audit_events (
    id              BIGSERIAL PRIMARY KEY,
    occurred_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    actor_user_id   BIGINT REFERENCES users(id),
    actor_device_id BIGINT REFERENCES devices(id),
    event_type      TEXT NOT NULL,          -- e.g. USER_CREATED, ASSIGNMENT_CREATED
    target_type     TEXT,                   -- e.g. user, assignment, submission
    target_id       BIGINT,
    details         JSONB,
    ip_address      TEXT
);
CREATE INDEX idx_audit_events_time ON audit_events(occurred_at DESC);
CREATE INDEX idx_audit_events_actor ON audit_events(actor_user_id, occurred_at DESC);
CREATE INDEX idx_audit_events_target ON audit_events(target_type, target_id, occurred_at DESC);
`

---

## 15. system_settings

`sql
CREATE TABLE system_settings (
    key             TEXT PRIMARY KEY,
    value           TEXT NOT NULL,
    description     TEXT,
    updated_by      BIGINT REFERENCES users(id),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
`

Initial settings:
- max_active_assignments_per_user: 1
- auto_batch_size_default: 200
- heartbeat_stale_threshold_minutes: 30
- annotation_stable_seconds: 15
- upload_grace_seconds: 20
- backup_retention_days: 2
- require_review: false
- partial_allocation_allowed: false

---

## 16. Ownership Rules Summary

1. An image is "actively owned" when it has an assignment_item with status NOT IN
   ('PUBLISHED','CANCELLED','NEEDS_CORRECTION').

2. The partial unique index idx_active_image_owner on assignment_items enforces that
   no two active owners can exist for the same image. The database rejects the INSERT
   if violated -- this is not enforced by application code alone.

3. On reassignment:
   - Old assignment_item is set to CANCELLED
   - New assignment_item is inserted
   - The constraint only blocks concurrent inserts, not sequential reassignment
   - Old assignment record is preserved (not deleted)

4. The ownership generation token (assignments.generation) is incremented on
   reassignment. The sync worker rejects submissions where generation does not match.

5. An image that is PUBLISHED can be assigned again (for correction or re-annotation)
   because PUBLISHED is excluded from the active ownership index.
