# AGENTS.md — Project Instructions for Antigravity and Future Agents

## Project Identity

NAS Data Annotation System — centralized multi-user annotation management.
Current version: 1.1.0 (single-PC baseline)
Target version: 2.0.0 (multi-user, central PostgreSQL, local agents)

## CRITICAL RULES (read before any change)

1. PostgreSQL is the sole authority for assignment ownership. Local SQLite is a
   durable recovery cache only. Never promote local SQLite to an assignment source.

2. The active batch (batches/batch_000001/ and state/state.db) contains live
   production data. Do not delete, overwrite, or migrate it without explicit approval.

3. config.env contains the live production configuration. Do not overwrite it.
   Provide .env.example templates; never commit real credentials.

4. X-AnyLabeling commercial licensing is an UNRESOLVED BLOCKER.
   Do not declare the system production-ready until commercial authorization
   is documented in docs/LICENSING.md.

5. Never silently overwrite a newer annotation. Conflicts must be surfaced and
   explicitly resolved by the master.

6. Never treat a missing JSON file as BACKGROUND_NEGATIVE automatically.
   The annotator must explicitly declare the background disposition.

7. Every assignment state change must be recorded in audit_events.

8. Database constraints (partial unique index on active ownership) are the
   enforcement layer for assignment exclusivity. Do not rely on application-level
   if-checks alone.

9. Never log passwords, tokens, secrets, or PII.

10. Do not run destructive migrations (DROP, DELETE, TRUNCATE on production tables)
    without explicit confirmation and a documented backup.

## Architecture Invariants

- Central API: FastAPI + Pydantic + SQLAlchemy + Alembic under backend/
- Central DB: PostgreSQL, accessed only by backend services (not by agents directly)
- Local agent: Python package under agent/; reads config.env for local paths
- Frontend: React + TypeScript + Vite + Tailwind under frontend/
- Transfer: rclone (existing implementation reused, not replaced)
- X-AnyLabeling: existing application, not replaced
- Workspace convention: ROOT/current -> ROOT/batches/batch_NNNNNN (preserved)
- Staging: REMOTE:DATASET/.staging/SUBMISSION_ID/ for safe NAS uploads

## Test Commands

Run all tests:
  bash scripts/test.sh                    # existing manager + desktop tests
  cd backend && pytest tests/             # backend tests (Phase 1+)
  cd agent && pytest tests/              # agent tests (Phase 3+)
  cd frontend && npx playwright test      # E2E tests (Phase 5+)

Run existing tests only (Phase 0):
  PYTHONPATH=. python3 -m unittest discover -s tests/ -v

## Key Files

  config.env                 -- single source of truth for local configuration
  scripts/manager.py         -- existing batch engine (preserve; adapt in Phase 3)
  state/state.db             -- live local SQLite (do not delete)
  docs/PROJECT_AUDIT.md      -- full audit of existing system
  docs/TARGET_ARCHITECTURE.md -- proposed architecture
  docs/MIGRATION_PLAN.md     -- phased implementation plan
  docs/DATA_MODEL.md         -- PostgreSQL schema and ownership rules
  docs/TEST_PLAN.md          -- complete test plan
  docs/OPERATIONS.md         -- deployment and operations guide
  docs/LICENSING.md          -- licensing inventory and open gates

## Implementation Phases

Phase 0: Audit and plan (CURRENT -- in progress)
Phase 1: Central foundation (backend auth, users, audit log, basic frontend)
Phase 2: Catalog and assignment engine (atomic ownership, exact range, batch)
Phase 3: Local agent integration (agent replaces manual multi-PC partition)
Phase 4: Synchronization and recovery (staging, publication, fencing, retries)
Phase 5: Dashboard and review (complete UI, SSE updates, conflict management)
Phase 6: Production hardening (concurrency tests, security review, backup restore)

Do not skip phases. Complete, test, and git-tag each phase before proceeding.

## Git Conventions

Tag before each phase: git tag v1.1.0-phase0, v1.1.0-phase1, etc.
Never force-push tags on shared branches.
Never commit .env, rclone.conf, or credentials.

## Open Decisions Requiring Human Input

1. X-AnyLabeling commercial license: contact CVHub520, obtain authorization.
2. AI model selection: confirm which models are used (affects Ultralytics license).
3. NAS credentials for sync worker: confirm separate SFTP user with restricted path.
4. Annotator PC Linux distro: confirm all PCs are Ubuntu 22.04 LTS.
5. Domain name for HTTPS: configure in Caddy before Phase 6.
6. Review workflow: confirm whether REVIEWER role is needed in v2.0.0.
