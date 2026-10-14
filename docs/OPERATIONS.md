# OPERATIONS.md — Installation, Deployment, Backup, Restore, Troubleshooting

Generated: 2026-10-14 | Target: Ubuntu Server 22.04 LTS

NOTE: This document covers the TARGET architecture (Phase 6 complete).
For the CURRENT single-PC workflow, see docs/WORKFLOW.md and README.md.

---

## 1. Prerequisites

### Central Server
- Ubuntu Server 22.04 LTS (or compatible Linux)
- Docker Engine 24+ and Docker Compose v2
- 4 GB RAM minimum, 8 GB recommended
- 20 GB disk for DB and logs (separate from NAS)
- Static IP or hostname reachable from annotator PCs
- Domain name with DNS A record (for HTTPS)

### Annotator PCs
- Ubuntu Desktop 22.04 LTS
- Python 3.11+
- rclone (same version as used on server)
- X-AnyLabeling (installed, commercial license verified)
- virtualenv at ~/xanylabeling-venv-new/bin/activate (or configured equivalent)
- Local SSD/HDD with sufficient space for batch (ROOT on local filesystem, not NAS)
- Network access to central server

---

## 2. Server Installation

### 2.1 Clone repository

`ash
git clone <repo-url> /opt/nas-annotation-system
cd /opt/nas-annotation-system
`

### 2.2 Configure environment

`ash
cp .env.example .env
chmod 600 .env
nano .env
`

Required values in .env:
`
SECRET_KEY=<generate: python3 -c "import secrets; print(secrets.token_hex(32))">
DATABASE_URL=postgresql://annotationuser:CHANGE_ME@db:5432/annotationdb
POSTGRES_USER=annotationuser
POSTGRES_PASSWORD=CHANGE_ME
POSTGRES_DB=annotationdb
FIRST_ADMIN_USERNAME=admin
FIRST_ADMIN_PASSWORD_FILE=/run/secrets/admin_password
RCLONE_CONFIG_PATH=/etc/rclone/rclone.conf
NAS_STAGING_SUFFIX=.staging
CORS_ORIGINS=https://your-domain.com
`

Create admin password secret:
`ash
python3 -c "import secrets; print(secrets.token_urlsafe(24))" > /etc/nas-annotation-admin-password
chmod 600 /etc/nas-annotation-admin-password
`

### 2.3 Configure rclone for the sync worker

`ash
sudo mkdir -p /etc/rclone
sudo cp ~/.config/rclone/rclone.conf /etc/rclone/rclone.conf
sudo chmod 600 /etc/rclone/rclone.conf
`

### 2.4 Start central services

`ash
cd /opt/nas-annotation-system
docker compose -f deploy/compose/docker-compose.yml up -d
`

### 2.5 Run database migrations

`ash
docker compose exec backend alembic upgrade head
`

### 2.6 Bootstrap first administrator

Runs ONCE. Safe to run again: will not recreate if admin already exists.
`ash
docker compose exec backend python -m app.scripts.bootstrap_admin
`

Verify:
`ash
curl https://your-domain.com/api/v1/health/
`

---

## 3. Annotator PC Installation

### 3.1 Clone repository (agent only)

`ash
git clone <repo-url> ~/nas-annotation-agent
cd ~/nas-annotation-agent
python3 -m venv agent-venv
source agent-venv/bin/activate
pip install -e agent/
`

### 3.2 Configure agent

`ash
cp config.env.example config.env
nano config.env
`

Add these agent-specific settings:
`
CENTRAL_API_URL=https://your-domain.com/api/v1
AGENT_USERNAME=annotator1
AGENT_PASSWORD_FILE=~/.nas-agent-password
DEVICE_KEY=pc1-unique-identifier
`

Set password:
`ash
echo -n "your-password" > ~/.nas-agent-password
chmod 600 ~/.nas-agent-password
`

### 3.3 Install systemd user service

`ash
bash deploy/systemd/install-agent.sh
systemctl --user enable --now nas-annotation-agent.service
`

### 3.4 Install desktop launcher

`ash
bash deploy/systemd/install-launcher.sh
`

This creates a desktop shortcut that runs the agent annotation launcher.

---

## 4. Development Setup

`ash
# Backend
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env.dev
# Edit .env.dev with local PostgreSQL settings

# Run PostgreSQL for dev
docker run -d --name annotation-pg \
  -e POSTGRES_USER=dev -e POSTGRES_PASSWORD=dev -e POSTGRES_DB=annotation_dev \
  -p 5432:5432 postgres:15

alembic upgrade head
uvicorn app.main:app --reload --port 8000

# Frontend
cd frontend
npm install
npm run dev

# Agent (dev mode)
cd agent
pip install -e .
python -m agent.cli --dev
`

---

## 5. Database Migrations

Apply pending migrations:
`ash
docker compose exec backend alembic upgrade head
`

Create a new migration:
`ash
docker compose exec backend alembic revision --autogenerate -m "description"
`

Rollback one step:
`ash
docker compose exec backend alembic downgrade -1
`

NEVER drop and recreate the production database to apply schema changes.
Always use Alembic migrations.

---

## 6. Backup

### 6.1 Scheduled PostgreSQL backup

Install cron job on server:
`ash
sudo cp deploy/backup/backup-postgres.sh /usr/local/bin/
sudo chmod +x /usr/local/bin/backup-postgres.sh
# Edit the script for your backup destination
sudo crontab -e
# Add: 0 2 * * * /usr/local/bin/backup-postgres.sh
`

backup-postgres.sh creates:
- pg_dump compressed backup at /var/backups/annotation-db/
- Timestamp in filename: annotation-db-YYYYMMDD-HHMMSS.sql.gz
- Retains last 14 daily backups
- Copies to offsite location if BACKUP_OFFSITE_PATH configured

### 6.2 Manual backup

`ash
docker compose exec db pg_dump -U annotationuser annotationdb | \
  gzip > /var/backups/annotation-db/manual-.sql.gz
`

### 6.3 Backup annotation files

Annotation JSON files are published to NAS. Back up NAS separately using
NAS-native snapshot/backup tools (Synology Hyper Backup, rsync to offsite, etc.).

---

## 7. Restore

### 7.1 Restore database backup

`ash
# Stop backend to prevent writes during restore
docker compose stop backend workers

# Restore
gunzip -c /var/backups/annotation-db/annotation-db-YYYYMMDD-HHMMSS.sql.gz | \
  docker compose exec -T db psql -U annotationuser annotationdb

# Restart
docker compose start backend workers

# Verify migrations are current
docker compose exec backend alembic current
`

### 7.2 Verify restored database

`ash
docker compose exec backend python -m app.scripts.verify_db
`

This checks:
- All foreign key references are valid
- Assignment ownership constraints are intact
- Published images have corresponding submission records
- Image catalog seq values are consistent

---

## 8. Upgrade

`ash
cd /opt/nas-annotation-system
git pull
docker compose pull
docker compose up -d --build
docker compose exec backend alembic upgrade head
`

Annotator PC agent update:
`ash
cd ~/nas-annotation-agent
git pull
source agent-venv/bin/activate
pip install -e agent/
systemctl --user restart nas-annotation-agent.service
`

---

## 9. Rollback

`ash
# Roll back one migration
docker compose exec backend alembic downgrade -1

# Or roll back to a specific revision
docker compose exec backend alembic downgrade <revision_id>

# Redeploy previous version
git checkout v1.x.x
docker compose up -d --build
`

---

## 10. Log Inspection

`ash
# Backend logs
docker compose logs -f backend

# Sync worker logs
docker compose logs -f workers

# Database logs
docker compose logs -f db

# Agent logs (annotator PC)
journalctl --user -u nas-annotation-agent.service -f

# Existing manager logs (if still used)
ls ROOT/logs/
`

---

## 11. Health Checks

`ash
# API health
curl https://your-domain.com/api/v1/health/

# Detailed health (admin token required)
curl -H "Authorization: Bearer TOKEN" https://your-domain.com/api/v1/health/detailed

# NAS connectivity (agent)
bash scripts/health.sh

# Database connectivity
docker compose exec backend python -c "from app.core.database import engine; engine.connect(); print('OK')"
`

---

## 12. Troubleshooting

### Agent cannot authenticate
- Verify CENTRAL_API_URL in config.env (https, not http)
- Check AGENT_PASSWORD_FILE permissions: chmod 600
- Verify user is active in management UI
- Check server logs: docker compose logs backend

### Upload stuck in PENDING
- Check NAS connectivity: bash scripts/health.sh
- Check sync worker: docker compose logs workers
- Check sync_jobs table: status, attempts, error columns
- If NAS is down: jobs will retry automatically when connectivity returns

### Conflict detected
- View conflict in management UI (Conflict Management page)
- Review affected images and both annotation versions
- Choose safe resolution option (do not use force-overwrite)
- Audit log records the resolution decision

### Database disk full
- Check: docker compose exec db df -h /var/lib/postgresql/data
- Extend volume or move old data
- Never delete backup files to free space (backup separately)

### Stale device warning on dashboard
- Check annotator PC is online and agent is running
- journalctl --user -u nas-annotation-agent.service -n 50
- If PC was replaced: register new device, admin transfers assignment

### X-AnyLabeling won't launch
- Check virtualenv path in config.env (XANYLABELING_VENV)
- Verify: source ~/xanylabeling-venv-new/bin/activate && xanylabeling --version
- Check ROOT/state/app.pid for stale PID file
- Commercial license gate: ensure license is cleared before production use
