# LICENSING.md — Dependency Inventory, Licenses, and Commercial-Use Notices

Generated: 2026-10-14 | Status: DRAFT — requires legal review before production

This document lists all direct and significant indirect dependencies, their licenses,
and any commercial-use restrictions that must be resolved before company deployment.

---

## 1. BLOCKING LICENSING GATE

### X-AnyLabeling

Repository: https://github.com/CVHub520/X-AnyLabeling
License: AGPL-3.0 (base application code)
Commercial use: The repository explicitly states "For commercial use, please contact
the author."

STATUS: NOT CLEARED FOR COMMERCIAL USE
Action required: Contact CVHub520 (https://github.com/CVHub520) and obtain written
commercial authorization before deploying this system for company annotation work.

Until this gate is cleared:
- The system must not be used in production for commercial annotation.
- This gate must be documented in every release note.
- Do NOT assume any payment or trial use implies commercial clearance.

---

## 2. Bundled AI Model Weights in X-AnyLabeling

X-AnyLabeling bundles or supports optional AI-assisted annotation models.
Each model has its own license independent of the application license.

| Model | License | Commercial Note |
|---|---|---|
| YOLOv8 (Ultralytics) | AGPL-3.0 | Commercial use requires separate Ultralytics Enterprise License |
| YOLOv5 (Ultralytics) | AGPL-3.0 | Same as above |
| Segment Anything Model (SAM, Meta) | Apache 2.0 | Commercial use permitted |
| SAM 2 (Meta) | Apache 2.0 | Commercial use permitted |
| GroundingDINO | Apache 2.0 | Commercial use permitted |
| EfficientSAM | Apache 2.0 | Commercial use permitted |
| CLIP (OpenAI) | MIT | Commercial use permitted |

IMPORTANT: If AI-assisted annotation (YOLOv8, YOLOv5) is used in the annotation
workflow, a separate Ultralytics commercial license is required.
If only the drawing tools are used (no AI models), only the X-AnyLabeling base
license applies.

Action required: Confirm which AI models are used in the deployed X-AnyLabeling
configuration, and obtain the appropriate licenses for each.

---

## 3. Backend Dependencies (Python)

All versions must be pinned in backend/requirements.txt.

| Package | License | Version (to pin) | Notes |
|---|---|---|---|
| fastapi | MIT | >=0.111 | |
| uvicorn[standard] | BSD | >=0.29 | |
| sqlalchemy | MIT | >=2.0 | |
| alembic | MIT | >=1.13 | |
| pydantic | MIT | >=2.0 | |
| pydantic-settings | MIT | >=2.0 | |
| argon2-cffi | MIT | >=23.1 | Argon2id password hashing |
| python-jose[cryptography] | MIT | >=3.3 | JWT |
| httpx | BSD | >=0.27 | HTTP client for tests |
| pytest | MIT | >=8.0 | |
| pytest-asyncio | Apache 2.0 | >=0.23 | |
| pytest-postgresql | LGPL | >=6.0 | Real PG for tests |
| psycopg2-binary | LGPL | >=2.9 | PostgreSQL adapter |
| watchdog | Apache 2.0 | >=4.0 | Filesystem events in agent |
| structlog | MIT | >=24.0 | Structured logging |
| anyio | MIT | >=4.0 | |

All licenses above are permissive or LGPL (runtime linking). No AGPL or GPL
packages in the backend unless explicitly reviewed.

---

## 4. Frontend Dependencies (Node/npm)

All versions pinned in package-lock.json.

| Package | License | Notes |
|---|---|---|
| react, react-dom | MIT | |
| typescript | Apache 2.0 | |
| vite | MIT | |
| @vitejs/plugin-react | MIT | |
| tailwindcss | MIT | |
| @tanstack/react-query | MIT | |
| react-hook-form | MIT | |
| zod | MIT | |
| react-router-dom | MIT | |
| axios | MIT | HTTP client |
| @radix-ui/react-* | MIT | Accessible component library |
| lucide-react | ISC | Icons |
| clsx | MIT | |
| date-fns | MIT | |
| recharts | MIT | Dashboard charts |

All frontend dependencies use MIT or compatible permissive licenses.

---

## 5. System Dependencies (Linux)

| Tool | License | Version | Notes |
|---|---|---|---|
| rclone | MIT | >= 1.67 (pin in docs) | File transfer to/from NAS |
| Python 3 | PSF | >= 3.11 | |
| PostgreSQL | PostgreSQL License | 15+ | Similar to BSD/MIT |
| Docker Engine | Apache 2.0 | 24+ | |
| Docker Compose | Apache 2.0 | v2+ | |
| Caddy | Apache 2.0 | 2.x | HTTPS reverse proxy |
| systemd | LGPL-2.1 | via OS | Service management |
| findmnt | GPL-2.0 | via util-linux | Filesystem type detection |
| flock | GPL-2.0 | via util-linux | Process locking |
| notify-send | GPL-2.0 | optional | Desktop notifications |
| Ubuntu 22.04 LTS | Various | | OS base |

GPL-2.0 tools (findmnt, flock, notify-send) are Linux system utilities used as
external processes. They are not linked into the application code, so their GPL
license does not affect the application's license.

---

## 6. Actions Required Before Production

| Item | Owner | Status |
|---|---|---|
| Obtain X-AnyLabeling commercial license | Legal / Management | OPEN |
| Confirm which AI models are used | DevOps / Management | OPEN |
| Obtain Ultralytics commercial license (if YOLOv8/v5 used) | Legal / Management | OPEN |
| Pin all Python dependency versions in requirements.txt | Development | OPEN |
| Pin rclone version in OPERATIONS.md and installer | Development | OPEN |
| Run npm audit in frontend/ | Development | OPEN |
| Legal review of complete dependency list | Legal | OPEN |

---

## 7. License Compatibility Summary

The application code (backend, frontend, agent) is intended for internal company use.
Internal use generally does not trigger copyleft requirements for AGPL or GPL
software. However, the X-AnyLabeling commercial-use restriction is explicit and
does not depend on license type -- it requires direct authorization from the author.

This document does not constitute legal advice. Consult legal counsel before deployment.
