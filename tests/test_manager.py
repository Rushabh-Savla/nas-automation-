import os
import stat
import tempfile
import unittest
from pathlib import Path

from scripts import manager as mod


class BatchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.remote = self.tmp / "remote"
        self.remote.mkdir()
        (self.remote / "dataset").mkdir()
        self.root = self.tmp / "local"
        self.root.mkdir()
        for index in range(1, 4):
            img = self.remote / "dataset" / f"image_{index:03d}.jpg"
            img.write_bytes((b"image" + bytes([index])) * 100)
        self.fake = self.tmp / "fake_rclone.py"
        self.fake.write_text(FAKE, encoding="utf-8")
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IXUSR)
        self.cfg = {
            "REMOTE": "fake",
            "DATASET": "dataset",
            "ROOT": str(self.root),
            "BATCH_SIZE": "2",
            "WORKER_INDEX": "0",
            "WORKER_COUNT": "1",
            "ANNOTATION_STABLE_SECONDS": "0",
            "UPLOAD_GRACE_SECONDS": "0",
            "TRANSFERS": "1",
            "CHECKERS": "1",
            "SFTP_CONCURRENCY": "1",
            "RETRIES": "1",
            "LOW_RETRIES": "1",
            "TIMEOUT": "5s",
            "CONNECT_TIMEOUT": "5s",
            "TRANSFER_TIMEOUT_SECONDS": "30",
            "IMAGE_EXTENSIONS": "jpg",
            "CONFLICT_MODE": "mtime_size",
            "VERIFY_MODE": "size",
            "BANDWIDTH": "",
            "NOTIFY": "0",
            "FREE_SPACE_FACTOR": "1.0",
            "BACKUP_RETENTION_DAYS": "1",
            "RCLONE_BIN": str(self.fake),
        }
        os.environ["FAKE_REMOTE"] = str(self.remote)
        self.paths = mod.ensurepaths(self.cfg)
        self.db = mod.dbopen(self.paths["db"])

    def tearDown(self):
        self.db.close()
        current = self.tmp / "local" / "current"
        if os.name == "nt":
            try:
                os.rmdir(str(current))
            except OSError:
                try:
                    os.unlink(str(current))
                except OSError:
                    pass
        for path in sorted(self.tmp.rglob("*"), key=lambda x: len(x.parts), reverse=True):
            try:
                if path.is_file() or path.is_symlink():
                    path.unlink()
                elif path.is_dir():
                    path.rmdir()
            except OSError:
                try:
                    path.unlink()
                except OSError:
                    pass
        try:
            self.tmp.rmdir()
        except OSError:
            pass

    def test_full_two_batch_lifecycle(self):
        self.assertEqual(mod.catalog(self.cfg, self.db), 3)

        bid = mod.createbatch(self.cfg, self.db)
        self.assertEqual(bid, 1)
        self.assertTrue(mod.download(self.cfg, self.db, bid))
        self.assertEqual(mod.status(self.cfg, self.db)["state"], "ANNOTATING")

        batch = self.paths["batches"] / "batch_000001"
        for index in (1, 2):
            path = batch / f"image_{index:03d}.json"
            path.write_text('{"version":"1.0","shapes":[]}', encoding="utf-8")
        mod.closebatch(self.cfg, self.db)
        complete, ready, total = mod.inspect(self.cfg, self.db, bid)
        self.assertTrue(complete)
        self.assertEqual((ready, total), (2, 2))
        self.assertEqual(mod.status(self.cfg, self.db)["state"], "UPLOAD_PENDING")

        self.assertTrue(mod.upload(self.cfg, self.db, bid))
        self.assertEqual(mod.status(self.cfg, self.db)["state"], "SYNCED")
        self.assertTrue((self.remote / "dataset" / "image_001.json").exists())
        self.assertTrue((self.remote / "dataset" / "image_002.json").exists())

        self.assertTrue(mod.cleanup(self.cfg, self.db, bid))
        self.assertIsNone(mod.current(self.db))

        bid2 = mod.createbatch(self.cfg, self.db)
        self.assertEqual(bid2, 2)
        self.assertTrue(mod.download(self.cfg, self.db, bid2))
        self.assertEqual(mod.status(self.cfg, self.db)["expected"], 1)

    def test_conflict_blocks_upload(self):
        self.assertEqual(mod.catalog(self.cfg, self.db), 3)
        bid = mod.createbatch(self.cfg, self.db)
        self.assertTrue(mod.download(self.cfg, self.db, bid))
        batch = self.paths["batches"] / f"batch_{bid:06d}"
        for index in (1, 2):
            (batch / f"image_{index:03d}.json").write_text('{"local":true}', encoding="utf-8")
        mod.closebatch(self.cfg, self.db)
        mod.inspect(self.cfg, self.db, bid)
        # Create a remote annotation after acquisition so it conflicts with the previously missing base.
        (self.remote / "dataset").mkdir(parents=True, exist_ok=True)
        (self.remote / "dataset" / "image_001.json").write_text('{"remote":true}', encoding="utf-8")
        self.assertFalse(mod.upload(self.cfg, self.db, bid))
        self.assertEqual(mod.status(self.cfg, self.db)["state"], "CONFLICT")

    def test_unannotated_images_require_confirmation(self):
        self.assertEqual(mod.catalog(self.cfg, self.db), 3)
        bid = mod.createbatch(self.cfg, self.db)
        self.assertTrue(mod.download(self.cfg, self.db, bid))
        batch = self.paths["batches"] / f"batch_{bid:06d}"
        (batch / "image_001.json").write_text('{"local":true}', encoding="utf-8")

        mod.closebatch(self.cfg, self.db)
        complete, ready, total = mod.inspect(self.cfg, self.db, bid)
        self.assertFalse(complete)
        self.assertEqual((ready, total), (1, 2))
        self.assertEqual(mod.status(self.cfg, self.db)["state"], "AWAITING_APPROVAL")

        mod.approve(self.cfg, self.db, "no")
        self.assertEqual(mod.status(self.cfg, self.db)["state"], "AWAITING_APPROVAL")

        mod.approve(self.cfg, self.db, "yes")
        self.assertEqual(mod.status(self.cfg, self.db)["state"], "UPLOAD_PENDING")
        self.assertTrue(mod.upload(self.cfg, self.db, bid))
        self.assertTrue((self.remote / "dataset" / "image_001.json").exists())
        self.assertFalse((self.remote / "dataset" / "image_002.json").exists())



FAKE = r'''#!/usr/bin/env python3
import json
import os
import shutil
import sys
from pathlib import Path

root = Path(os.environ["FAKE_REMOTE"])
args = sys.argv[1:]
cmd = args.pop(0)

def val(flag, default=None):
    if flag not in args:
        return default
    i = args.index(flag)
    return args[i + 1]

def remote_path(text):
    name, path = text.split(":", 1)
    return root / path.lstrip("/")

def files_from():
    text = val("--files-from-raw")
    if not text:
        return []
    return [x for x in Path(text).read_text().splitlines() if x]

def copied(source, dest, names):
    if source.startswith("fake:"):
        base = remote_path(source)
        target = Path(dest)
        for name in names:
            src = base / name
            if src.exists():
                out = target / name
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, out)
    else:
        base = Path(source)
        target = remote_path(dest)
        target.mkdir(parents=True, exist_ok=True)
        for name in names:
            src = base / name
            if src.exists():
                out = target / name
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, out)

if cmd == "version":
    print("fake")
elif cmd == "lsf":
    base = remote_path(args[0])
    for path in sorted(p for p in base.rglob("*") if p.is_file()):
        rel = path.relative_to(base).as_posix()
        if path.suffix.lower() == ".json" or path.suffix.lower() == ".jpg":
            print(f"{rel}\t{path.stat().st_size}")
elif cmd == "lsjson":
    base = remote_path(args[0])
    names = files_from()
    out = []
    for name in names:
        path = base / name
        if not path.exists():
            continue
        out.append({"Path": name, "Size": path.stat().st_size, "ModTime": __import__('datetime').datetime.fromtimestamp(path.stat().st_mtime, tz=__import__('datetime').timezone.utc).isoformat().replace('+00:00','Z'), "Hashes": {}})
    print(json.dumps(out))
elif cmd == "copy":
    source = args[0]
    dest = args[1]
    copied(source, dest, files_from())
elif cmd == "copyto":
    source = args[0]
    dest = Path(args[1])
    src = remote_path(source)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
else:
    raise SystemExit(2)
'''


if __name__ == "__main__":
    unittest.main()
