# XAnyLabeling Batch Annotation System

## One rule

**Edit only `config.env`.**

Every script and background systemd job reads the same file at runtime. Change a path, dataset, batch size, bandwidth, retry policy or worker setting there; the next run uses the new value.

No script needs to be edited for normal configuration changes.

## Workflow

```text
NAS
 │
 │ catalog (metadata only)
 ▼
local state.db
 │
 │ select next BATCH_SIZE images
 ▼
local current batch
 │
 ▼
XAnyLabeling
 │
 │ annotation JSONs saved locally
 ▼
local backup
 │
 │ batch complete
 ▼
controlled Rclone upload of JSONs only
 │
 ▼
NAS
 │
 │ verified
 ▼
local batch removed
 │
 ▼
next batch
```

Only one batch is kept locally. Default: 200 images.

## 1. Configure

Open:

```bash
nano config.env
```

The important settings are:

```bash
REMOTE="annotation_nas"
DATASET="ai_data_collection/Fire_Safety_Equipement_Datasets/dataset"
ROOT="${HOME}/nas_annotation_workspace"
BATCH_SIZE=200
BANDWIDTH="10M"
WORKER_INDEX=0
WORKER_COUNT=1
XANYLABELING="xanylabeling"
```

Common changes:

```text
BATCH_SIZE=100       # keep only 100 images locally
ROOT="/mnt/ssd/ann" # move workspace to another local disk
DATASET="..."      # change dataset
BANDWIDTH="20M"    # allow more transfer bandwidth
WORKER_INDEX=1      # second worker
WORKER_COUNT=2      # two workers total
```

## 2. Install once

```bash
bash scripts/install.sh
```

The installer validates the real local storage and NAS access, then creates two lightweight systemd timers automatically. You do not need to edit or manage unit files yourself.

You do **not** need to edit generated systemd files when changing configuration.
The manager reads `config.env` again on every run.

## 3. Start annotation

```bash
bash scripts/start_annotation.sh
```

The script:

1. makes a catalog if necessary;
2. downloads the next batch;
3. opens XAnyLabeling on the local batch;
4. waits for annotation;
5. detects whether all batch images have annotations;
6. uploads only the JSON files;
7. verifies the upload;
8. removes the completed local batch;
9. obtains the next batch.

## 4. Unannotated/background images

A batch does **not** require every image to have an annotation JSON. This is important for training datasets that intentionally contain negative/background images.

After XAnyLabeling is closed, the manager checks the batch:

```text
200 total
185 annotated
15 unannotated
```

The system then enters `AWAITING_APPROVAL` and the interactive workflow shows:

```text
WARNING: 15 images have no annotations.
These may be intentional background/negative images.
Proceed with upload and move to the next batch? [y/N]
```

### Yes

The batch is accepted. Only the 185 JSON files that actually exist are uploaded. The 15 unannotated images are simply treated as valid background images. No empty JSON files are created.

After verification, the local batch is removed and the next batch starts.

### No

Nothing is uploaded and nothing is deleted. The batch remains safely on local storage. Run `start_annotation.sh` again later to reopen the same batch and continue annotation.

Invalid JSON files are different: they block the batch until corrected because they indicate a broken annotation file rather than an intentional unannotated image.

## 5. Change settings later

Edit only:

```bash
nano config.env
```

Examples:

```text
BATCH_SIZE=100
ROOT="/mnt/ssd/annotation"
DATASET="ai_data_collection/anpr_selection/dataset"
BANDWIDTH="5M"
```

Most changes take effect on the next manager run. `sync_now.sh` forces an immediate run:

```bash
bash scripts/sync_now.sh
```

If `REMOTE`, `DATASET`, `WORKER_INDEX`, `WORKER_COUNT`, `IMAGE_EXTENSIONS` or `EXCLUDE` changes, the manager invalidates the old catalog and rebuilds it automatically before continuing, provided no batch is active. It never destroys an active local batch just because configuration changed.

## 6. If NAS goes offline

The current batch remains local and annotation can continue.

Uploads remain pending until NAS returns. No local work is deleted because of a NAS failure.

## 7. Useful commands

```bash
bash scripts/status.sh
bash scripts/health.sh
bash scripts/sync_now.sh
bash scripts/catalog.sh
bash scripts/cleanup.sh
```

Conflict:

```bash
bash scripts/resolve.sh path/to/file.json local
bash scripts/resolve.sh path/to/file.json remote
```

## 7. Important rule for XAnyLabeling

Always open the local path:

```text
<ROOT>/current
```

Never open the NAS mount in XAnyLabeling.

## Desktop GUI wrapper

This project now includes a lightweight Tkinter desktop application that wraps the
existing manager and preserves the authoritative batch logic. The GUI does not
replace the manager, Rclone workflow, or SQLite state model; it simply exposes the
existing workflow in a user-friendly interface.

Launch it from the project root:

```bash
./run_gui.sh
```

or directly:

```bash
python3 desktop_app.py
```

The GUI performs the same project actions that the scripts already expose, including:

- loading and saving configuration from `config.env`
- running the existing manager status and sync behavior
- starting XAnyLabeling on the active local batch
- closing and reviewing the current batch
- prompting for approval when intentionally unannotated images are present
- showing progress and logs without bypassing the project state machine

The GUI is intentionally thin and uses the real manager scripts rather than building
an independent duplicate workflow.

## 8. What is configurable

`config.env` controls:

- NAS remote and dataset path
- local workspace
- batch size
- transfer concurrency
- SFTP concurrency
- bandwidth
- retry/timeouts
- annotation stability timing
- backup retention
- multi-PC worker partitioning
- image extensions and exclusions
- conflict/verification mode
- XAnyLabeling command
- notifications

The systemd scheduler wakes the manager every minute. `SYNC_INTERVAL` in `config.env` controls whether a normal pass is due, while `sync_now.sh` forces an immediate pass. You never need to edit the systemd units.

## Safety

The system never uses `--ignore-existing` for annotation updates.

A remote change detected since the batch baseline produces `CONFLICT` instead of a silent overwrite.

A local batch is removed only after annotation upload and verification succeed.

Unsynchronized local annotations remain local.

## GUI summary

- Configuration remains authoritative in `config.env`.
- All batch operations still pass through the existing manager logic.
- XAnyLabeling is launched in a separate process against the local batch folder.
- The desktop app is built for ergonomics, not for reimplementing the data workflow.
- The underlying batch, conflict, retry, and approval logic remain the real source of truth.
