# TEST_PLAN.md — Automated Test Plan

Generated: 2026-10-14

---

## 1. Test Infrastructure

| Tool | Purpose |
|---|---|
| pytest | Backend unit + integration tests |
| pytest-asyncio | Async FastAPI route tests |
| httpx | FastAPI test client |
| pytest-postgresql | Real PostgreSQL instance for transaction/concurrency tests |
| testcontainers-python | PostgreSQL Docker container for CI |
| threading / concurrent.futures | Concurrency simulation |
| Playwright | Browser end-to-end tests |
| unittest (existing) | Existing manager.py tests (must keep passing) |
| Fake rclone harness (existing) | Extended for agent transfer tests |

SQLite-based tests alone cannot prove PostgreSQL locking and constraint behavior.
All assignment concurrency tests must run against a real PostgreSQL instance.

---

## 2. Authentication Tests

| Test | Assertion |
|---|---|
| Correct login | Returns session token / cookie |
| Wrong password | Returns 401, does not reveal whether username exists |
| Nonexistent username | Returns 401, identical response time as wrong password |
| Disabled account | Returns 403 after correct credentials |
| Expired session | Returns 401 |
| Revoked session | Returns 401 |
| Accessing protected endpoint without token | Returns 401 |
| Annotator accessing admin endpoint | Returns 403 |
| One annotator accessing another user's assignments | Returns 403 |
| Rate limit: >10 failed logins/minute | Returns 429 |
| Audit log records login attempt | audit_events contains LOGIN_ATTEMPT |

---

## 3. User Management Tests

| Test | Assertion |
|---|---|
| MASTER creates user | User appears in DB with hashed password |
| MASTER disables user | User cannot log in |
| ANNOTATOR tries to create user | Returns 403 |
| Duplicate username rejected | Returns 409 |
| Safe access reset | New token issued; old sessions revoked |

---

## 4. Assignment Tests (CRITICAL)

### 4.1 Exact Range

| Test | Assertion |
|---|---|
| Valid range 1-100 to active user | Assignment created; all 100 items in DB |
| Range outside catalog | Returns 422 |
| Range with zero images | Returns 422 |
| Assign to disabled user | Returns 422 |
| Range includes already-active image | Returns 409 with conflict details |
| Partial overlap: images 1-50 then 40-100 | Second request returns 409 for overlap |

### 4.2 Automatic Batch

| Test | Assertion |
|---|---|
| Batch of 10 from 1000-image catalog | 10 images assigned in catalog order |
| No eligible images remaining | Returns 404 with message |
| Batch excludes already-active images | Active images not in new batch |
| Batch excludes published images | Published images not in new batch |

### 4.3 Concurrency (CRITICAL)

| Test | Assertion |
|---|---|
| 10 concurrent exact-range requests for same range | Exactly 1 succeeds; 9 return 409 |
| 5 concurrent auto-batch requests | No image appears in more than 1 batch |
| Rapid-fire assign + cancel + reassign | Ownership consistent in DB at all times |

Implementation: Use threading to fire concurrent requests. Assert DB contains no
image with more than one non-cancelled assignment_item in active status.

### 4.4 Assignment State Transitions

| Test | Assertion |
|---|---|
| Cancel active assignment | Items set to CANCELLED; image eligible again |
| Reassign cancelled assignment | New assignment created; generation incremented |
| Reassign while image submitted | Old item cancelled; new assignment gets higher generation |
| Pause assignment | Status set to PAUSED; agent heartbeat not affected |
| Complete assignment | All items PUBLISHED; assignment status COMPLETED |

---

## 5. Catalog Tests

| Test | Assertion |
|---|---|
| Scan 20-image dataset | 20 images in DB with correct seq and paths |
| Second scan (no changes) | Same images, same seq, no new revision created |
| Third scan (2 images added) | New revision created; old seq unchanged |
| Scan with path traversal attempt | Path rejected; error logged |
| Scan with unreadable file | Error recorded; other files proceed |
| Scan with duplicate path | Error recorded; duplicate not inserted |
| Range assignment after new revision | Old range still maps to same images (old revision) |

---

## 6. Annotation and Synchronization Tests

| Test | Assertion |
|---|---|
| Valid JSON submitted | validation passes; submission queued |
| Invalid JSON syntax | Submission rejected with schema error |
| Missing annotation file | NOT treated as BACKGROUND_NEGATIVE automatically |
| Explicit BACKGROUND_NEGATIVE disposition | Accepted; no JSON required |
| File still being written (unstable mtime) | Agent waits; does not submit |
| Local file modified after submission | New version created; old not overwritten |
| Duplicate upload retry (same idempotency key) | Returns existing result; no duplicate |
| Partial upload (upload command killed mid-run) | Staging file present; publication not recorded |
| Checksum mismatch after upload | Verification fails; FAILED status; retry |
| NAS unavailable during upload | Job queued; retry scheduled; outbox not cleared |
| NAS reconnects | Pending jobs resume and complete |
| Conflicting canonical file detected | Conflict recorded; master notified |
| Stale ownership generation | Submission rejected with STALE status |
| Reassignment while old agent offline | Old agent's pending uploads rejected on reconnect |
| Old agent reconnects after reassignment | Local changes preserved; canonical not overwritten |

---

## 7. Recovery Tests

| Test | Assertion |
|---|---|
| PC restart mid-annotation | Agent resumes same assignment; no duplicate created |
| Agent restart mid-download | Download resumes or restarts safely |
| Agent restart mid-upload | Upload retried from outbox; idempotency prevents duplicate |
| Server restart with pending sync jobs | Jobs discovered and resumed |
| Database restart | Committed data intact; pending jobs resume |
| Disk full during download | Download fails; job marked FAILED; no data corruption |
| Permission failure on local workspace | Error reported; job blocked; no data loss |
| Stale device (no heartbeat > threshold) | Master dashboard shows alert; ownership preserved |

---

## 8. Validation Tests

| Test | Assertion |
|---|---|
| Valid annotation JSON for X-AnyLabeling format | Passes all checks |
| Missing image reference in JSON | Validation error |
| Class name not in configured class list | Validation error |
| Bounding box outside image dimensions | Validation error |
| Non-finite coordinate value | Validation error |
| Duplicate shape ID | Validation error (if schema requires unique IDs) |
| Empty shapes array | Accepted (valid annotation with no shapes) |
| JSON with UTF-8 BOM | Accepted (Python json.load handles BOM via utf-8-sig) |

---

## 9. Frontend Tests (Playwright)

| Test | Assertion |
|---|---|
| Master login | Dashboard loads with real data |
| User creation | New user appears in list |
| User disable | User cannot log in |
| Assignment creation (exact range) | Assignment appears with correct image count |
| Conflict response display | Conflict details visible with affected images |
| Progress updates | Dashboard metrics change as agent reports |
| Submission status | Per-image status updates visible |
| Validation error display | Validation errors shown with clear messages |
| Recovery state | Recovery status visible for stale device |
| Unauthorized page access | Redirect to login |
| Empty dataset state | "No images cataloged" message shown |
| No-work state | "All images complete" message shown |

---

## 10. End-to-End Acceptance Test

Uses a 20-image test dataset and 3 test users (master, annotator_x, annotator_y, annotator_z).

### Setup
1. Create test dataset on NAS (or local filesystem with fake rclone)
2. Run catalog scan: verify 20 images in DB
3. Create users: annotator_x, annotator_y, annotator_z

### Assignment
4. Assign images 1-5 to annotator_x (catalog seq 0-4)
5. Assign images 6-10 to annotator_y (catalog seq 5-9)
6. Assign images 11-20 to annotator_z (catalog seq 10-19)
7. Assert: DB has 3 assignments, 20 assignment_items, no overlaps

### Agent workflow
8. annotator_x agent: download and verify only images 1-5
9. annotator_y agent: download and verify only images 6-10
10. Create sample annotation JSONs for all assigned images
11. Submit annotations through API
12. Sync worker validates and publishes

### Dashboard verification
13. Dashboard shows: 20 total, 20 assigned, 20 published, 0 conflicts

### Overlap rejection
14. Attempt to assign image 3 (already owned by annotator_x) to annotator_y
15. Assert: rejected with 409 and conflict details

### NAS outage simulation
16. Make NAS unavailable (block rclone remote or use failing mock)
17. Trigger upload: assert job queued, upload not published
18. Restore NAS: assert upload completes, publication recorded

### PC restart simulation
19. Clear agent state (simulate crash): delete agent local SQLite
20. Agent restarts: fetches manifest from API, recovers assignment
21. Assert: no duplicate assignment created; same assignment ID used

### Stale agent after reassignment
22. Cancel annotator_z assignment; reassign images 11-20 to annotator_x
23. Simulate old annotator_z agent reconnecting with stale generation token
24. Assert: submission from stale agent rejected; annotator_x's newer work preserved

### Backup restore
25. Create pg_dump backup of test DB
26. Restore into isolated test DB
27. Assert: all assignment history, image records, and publication records intact
28. Assert: all file references in restored DB are valid

### All assertions must be verified by code and produce real test output.
### Do not substitute test descriptions for executed tests.

---

## 11. Regression Guard

After every phase, run:
  bash scripts/test.sh        # existing manager + desktop_app tests
  pytest backend/tests/       # backend tests
  pytest agent/tests/         # agent tests

Existing tests must not regress. New tests are added in the same test run.
