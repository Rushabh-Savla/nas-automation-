#!/usr/bin/env python3
"""Tkinter desktop GUI for the existing NAS batch annotation workflow.

This GUI intentionally wraps the authoritative manager scripts instead of
re-implementing the batch engine. All operational behavior remains delegated to the
existing project files and persistent SQLite state.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

import tkinter as tk
from tkinter import messagebox, ttk


PROJECT_ROOT = Path(__file__).resolve().parent
CONFIG_PATH = PROJECT_ROOT / "config.env"
SCRIPTS_DIR = PROJECT_ROOT / "scripts"


def normalize_remote_path(value: str, remote_name: str | None = None) -> str:
    """Normalize a dataset path and strip any configured remote prefix."""
    text = (value or "").strip()
    if not text:
        return text
    text = text.replace("\\", "/")
    if text.startswith("/"):
        return text.lstrip("/")

    remote_prefix = (remote_name or "").strip()
    if remote_prefix:
        remote_prefix = remote_prefix.strip().rstrip(":/")
        for candidate in (f"{remote_prefix}:", f"{remote_prefix}/"):
            if text.startswith(candidate):
                text = text[len(candidate):]
                break

    if ":" in text:
        head, rest = text.split(":", 1)
        if rest:
            return rest.strip("/")
    if "/" in text:
        head, rest = text.split("/", 1)
        if remote_prefix and head == remote_prefix:
            return rest.strip("/")
    return text.strip("/")


def read_config_file(path: Path | str = CONFIG_PATH) -> Dict[str, str]:
    config = {}
    file_path = Path(path)
    if not file_path.exists():
        return config
    for raw_line in file_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        value = os.path.expandvars(os.path.expanduser(value))
        config[key] = value
    return config


def is_local_path(path_value: str) -> bool:
    text = (path_value or "").strip()
    if not text:
        return False
    candidate = Path(text).expanduser()
    if candidate.as_posix() in {"/proc", "/sys", "/dev", "/run"}:
        return False
    if not candidate.exists():
        return candidate.parent.exists() and str(candidate).startswith("/")
    try:
        fs = subprocess.run(
            ["findmnt", "-T", str(candidate), "-o", "FSTYPE", "-n"],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return True
    fstype = (fs.stdout or "").strip()
    if fstype.lower() in {"cifs", "nfs", "nfs4", "fuse.rclone", "fuse.sshfs", "sshfs"}:
        return False
    return True


def validate_config(cfg: Dict[str, str]) -> Tuple[bool, List[str]]:
    errors: List[str] = []
    remote = (cfg.get("REMOTE") or "").strip()
    dataset = (cfg.get("DATASET") or "").strip()
    root = (cfg.get("ROOT") or "").strip()
    batch_size = (cfg.get("BATCH_SIZE") or "200").strip()
    try:
        batch_value = int(batch_size)
        if batch_value <= 0:
            errors.append("BATCH_SIZE must be greater than zero.")
    except ValueError:
        errors.append("BATCH_SIZE must be an integer.")

    if not remote:
        errors.append("REMOTE is required in config.env.")
    if not dataset:
        errors.append("DATASET is required in config.env.")
    if root:
        root_path = Path(root).expanduser()
        if not root_path.exists():
            parent = root_path.parent
            if not parent.exists():
                errors.append(f"ROOT path does not exist: {root}")
        if not is_local_path(str(root_path)):
            errors.append("ROOT must be a local filesystem, not a NAS mount or remote filesystem.")
    else:
        errors.append("ROOT is required in config.env.")

    normalized = normalize_remote_path(dataset)
    if "\\" in dataset:
        dataset = normalized
    if not normalized:
        errors.append("DATASET must be a path relative to the remote, e.g. ai_data_collection/test/images_yolo8")
    if ":" in dataset and not dataset.startswith("/"):
        # Accept a user-entered remote prefix only temporarily and normalize it away.
        dataset = normalized

    rclone_bin = (cfg.get("RCLONE_BIN") or "rclone").strip()
    if not shutil.which(rclone_bin):
        errors.append(f"Rclone executable not found: {rclone_bin}")

    xany = (cfg.get("XANYLABELING") or "xanylabeling").strip()
    if not xany:
        errors.append("XANYLABELING executable is required.")

    return (not errors, errors)


def save_config(path: Path | str, values: Dict[str, str]) -> None:
    """Update config.env in place while preserving unrelated content as much as possible."""
    target = Path(path)
    existing = target.read_text(encoding="utf-8") if target.exists() else ""
    lines = existing.splitlines()
    updated: List[str] = []
    seen = set()
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            updated.append(line)
            continue
        key, _ = stripped.split("=", 1)
        key = key.strip()
        if key in values:
            value = str(values[key]).strip()
            if value.isdigit():
                line_text = f"{key}={value}"
            else:
                line_text = f'{key}="{value}"'
            updated.append(line_text)
            seen.add(key)
        else:
            updated.append(line)
    for key, value in values.items():
        if key in seen:
            continue
        value = str(value).strip()
        if value.isdigit():
            updated.append(f"{key}={value}")
        else:
            updated.append(f'{key}="{value}"')
    content = "\n".join(updated) + ("\n" if updated else "")
    temp_path = target.with_suffix(target.suffix + ".tmp")
    temp_path.write_text(content, encoding="utf-8")
    os.replace(temp_path, target)


def build_xanylabeling_command(xany_cmd: str, working_dir: str, launch_script: str) -> List[str]:
    """Build a bash command that activates the environment and launches XAnyLabeling from the batch directory."""
    activation = (launch_script or "").strip()
    command = f"cd '{working_dir}'"
    if activation:
        command += f" && {activation}"
    command += f" && QT_OPENGL=software {xany_cmd} --qt-platform xcb"
    return ["bash", "-lc", command]


def manager_runner(*args: str) -> Tuple[int, str]:
    command = [sys.executable, str(SCRIPTS_DIR / "manager.py"), *args]
    proc = subprocess.run(command, capture_output=True, text=True, check=False)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def run_script(script_name: str, *args: str) -> Tuple[int, str]:
    command = ["bash", str(SCRIPTS_DIR / script_name), *args]
    proc = subprocess.run(command, capture_output=True, text=True, check=False)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def parse_status(output: str) -> Dict[str, object]:
    if not output:
        return {}
    text = output.strip()
    if not text:
        return {}
    start = text.find("{")
    if start == -1:
        return {}
    decoder = json.JSONDecoder()
    for offset in range(start, len(text)):
        if text[offset] != "{":
            continue
        try:
            payload, end = decoder.raw_decode(text[offset:])
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            return payload
    return {}


def query_status() -> Dict[str, object]:
    code, stdout = manager_runner("status")
    status = parse_status(stdout)
    if status:
        return status
    return {"state": "UNKNOWN", "error": stdout.strip() or "status unavailable"}


def health_check() -> bool:
    code, _ = run_script("health.sh")
    return code == 0


def build_xanylabeling_launch_script() -> str:
    return "source ~/xanylabeling-venv-new/bin/activate"


class AnnotationDesktopApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("NAS Batch Annotation Manager")
        self.geometry("1200x850")
        self.minsize(980, 700)
        self.project_root = PROJECT_ROOT
        self.config_path = CONFIG_PATH
        self.active_task: str | None = None
        self.after_id: str | None = None
        self._configure_style()
        self._make_ui()
        self.refresh_all()

    def _configure_style(self) -> None:
        self.style = ttk.Style()
        try:
            self.style.theme_use("clam")
        except Exception:
            pass

    def _make_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        main = ttk.Frame(self, padding=12)
        main.pack(fill="both", expand=True)

        title = ttk.Label(main, text="NAS Batch Annotation Desktop", font=("TkDefaultFont", 16, "bold"))
        title.grid(row=0, column=0, sticky="w", pady=(0, 12))

        config_frame = ttk.LabelFrame(main, text="Project configuration")
        config_frame.grid(row=1, column=0, sticky="ew", padx=0, pady=(0, 12))
        config_frame.columnconfigure(1, weight=1)

        fields = [
            ("Remote source", "REMOTE"),
            ("Dataset path", "DATASET"),
            ("Local destination", "ROOT"),
            ("Batch size", "BATCH_SIZE"),
            ("Bandwidth", "BANDWIDTH"),
            ("Transfer concurrency", "TRANSFERS"),
            ("Retries", "RETRIES"),
            ("Config file", "CONFIG_PATH"),
        ]
        self.config_vars = {}
        for index, (label, key) in enumerate(fields):
            ttk.Label(config_frame, text=f"{label}:").grid(row=index, column=0, sticky="w", padx=(12, 8), pady=6)
            entry = ttk.Entry(config_frame)
            entry.grid(row=index, column=1, sticky="ew", padx=(0, 10), pady=6)
            self.config_vars[key] = entry

        actions = ttk.Frame(config_frame)
        actions.grid(row=len(fields), column=0, columnspan=2, sticky="ew", padx=12, pady=(8, 12))
        actions.columnconfigure(0, weight=1)
        ttk.Button(actions, text="Save Configuration", command=self.save_configuration).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ttk.Button(actions, text="Open config file", command=self.open_config_file).grid(row=0, column=1, sticky="ew", padx=(8, 0))

        summary_frame = ttk.LabelFrame(main, text="NAS and batch status")
        summary_frame.grid(row=2, column=0, sticky="nsew", pady=(0, 12))
        summary_frame.columnconfigure(1, weight=1)

        self.status_var = tk.StringVar(value="Checking status...")
        self.nas_var = tk.StringVar(value="Checking connection...")
        self.progress_var = tk.StringVar(value="Waiting for catalog state...")

        ttk.Label(summary_frame, text="Status:").grid(row=0, column=0, sticky="w", padx=12, pady=6)
        ttk.Label(summary_frame, textvariable=self.status_var, foreground="#1f1f1f").grid(row=0, column=1, sticky="w", padx=(0, 12), pady=6)

        ttk.Label(summary_frame, text="NAS:").grid(row=1, column=0, sticky="w", padx=12, pady=6)
        ttk.Label(summary_frame, textvariable=self.nas_var, foreground="#1f1f1f").grid(row=1, column=1, sticky="w", padx=(0, 12), pady=6)

        ttk.Label(summary_frame, text="Progress:").grid(row=2, column=0, sticky="w", padx=12, pady=6)
        ttk.Label(summary_frame, textvariable=self.progress_var, foreground="#1f1f1f").grid(row=2, column=1, sticky="w", padx=(0, 12), pady=6)

        buttons = ttk.Frame(main)
        buttons.grid(row=3, column=0, sticky="ew", pady=(0, 12))
        buttons.columnconfigure((0, 1, 2, 3, 4), weight=1)

        self.action_buttons = {
            "download": ttk.Button(buttons, text="Download Images", command=self.download_images),
            "upload": ttk.Button(buttons, text="Upload images and labels", command=self.upload_images),
            "annotate": ttk.Button(buttons, text="Start annotation", command=self.start_annotation),
            "finish": ttk.Button(buttons, text="Finish annotation for batch", command=self.finish_batch),
            "project": ttk.Button(buttons, text="Complete project", command=self.complete_project),
        }
        positions = [(0, 0), (0, 1), (0, 2), (0, 3), (0, 4)]
        for (name, button), (row, col) in zip(self.action_buttons.items(), positions):
            button.grid(row=row, column=col, sticky="ew", padx=4)

        log_frame = ttk.LabelFrame(main, text="Activity log")
        log_frame.grid(row=4, column=0, sticky="nsew")
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self.log_widget = tk.Text(log_frame, height=16, wrap="word")
        self.log_widget.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)

        scroll = ttk.Scrollbar(log_frame, command=self.log_widget.yview)
        scroll.grid(row=0, column=1, sticky="ns", pady=8)
        self.log_widget.config(yscrollcommand=scroll.set)

    def log(self, text: str) -> None:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        self.log_widget.insert(tk.END, f"[{stamp}] {text}\n")
        self.log_widget.see(tk.END)
        self.update_idletasks()

    def load_config_values(self) -> Dict[str, str]:
        cfg = read_config_file(self.config_path)
        remote = cfg.get("REMOTE", "")
        dataset = cfg.get("DATASET", "")
        root = cfg.get("ROOT", "")
        batch = cfg.get("BATCH_SIZE", "200")
        bandwidth = cfg.get("BANDWIDTH", "")
        transfers = cfg.get("TRANSFERS", "1")
        retries = cfg.get("RETRIES", "3")
        values = {
            "REMOTE": remote,
            "DATASET": dataset,
            "ROOT": root,
            "BATCH_SIZE": batch,
            "BANDWIDTH": bandwidth,
            "TRANSFERS": transfers,
            "RETRIES": retries,
            "CONFIG_PATH": str(self.config_path),
        }
        for key, widget in self.config_vars.items():
            if key == "CONFIG_PATH":
                widget.delete(0, tk.END)
                widget.insert(0, str(self.config_path))
            else:
                widget.delete(0, tk.END)
                widget.insert(0, values.get(key, ""))
        return cfg

    def save_configuration(self) -> None:
        remote_name = self.config_vars["REMOTE"].get().strip()
        values = {
            "REMOTE": remote_name,
            "DATASET": normalize_remote_path(self.config_vars["DATASET"].get().strip(), remote_name),
            "ROOT": self.config_vars["ROOT"].get().strip(),
            "BATCH_SIZE": self.config_vars["BATCH_SIZE"].get().strip(),
            "BANDWIDTH": self.config_vars["BANDWIDTH"].get().strip(),
            "TRANSFERS": self.config_vars["TRANSFERS"].get().strip(),
            "RETRIES": self.config_vars["RETRIES"].get().strip(),
        }
        ok, errors = validate_config(values)
        if not ok:
            messagebox.showerror("Invalid configuration", "\n".join(errors))
            return
        save_config(self.config_path, values)
        self.log(f"Saved configuration to {self.config_path}")
        self.refresh_all()

    def open_config_file(self) -> None:
        try:
            if sys.platform.startswith("linux"):
                subprocess.Popen(["xdg-open", str(self.config_path)])
            else:
                subprocess.Popen(["nano", str(self.config_path)])
            self.log(f"Opened configuration file: {self.config_path}")
        except Exception as exc:
            self.log(f"Could not open config file: {exc}")

    def refresh_all(self) -> None:
        cfg = self.load_config_values()
        if not cfg:
            self.status_var.set("Configuration missing")
            self.nas_var.set("Unavailable")
            self.progress_var.set("No project config loaded")
            return

        ok, errors = validate_config(cfg)
        if not ok:
            self.status_var.set("Configuration invalid")
            self.nas_var.set("Needs correction")
            self.progress_var.set("; ".join(errors[:2]))
            return

        self.status_var.set("Configuration loaded")
        self.nas_var.set("Checking connection...")

        try:
            connected = health_check()
            if connected:
                self.nas_var.set("Connected")
            else:
                self.nas_var.set("Disconnected")
        except Exception:
            self.nas_var.set("Disconnected")

        status = query_status()
        state = status.get("state", "IDLE")
        catalog = status.get("catalog", 0)
        done = status.get("done", 0)
        batch = status.get("batch")
        counts = status.get("counts", {})
        annotated = int(counts.get("ANNOTATED", counts.get("annotated", 0) or 0))
        unannotated = int(counts.get("UNANNOTATED", counts.get("unannotated", 0) or 0))

        for name, button in self.action_buttons.items():
            button.configure(state="normal")

        if state == "AWAITING_APPROVAL":
            self.status_var.set("Project state: AWAITING_APPROVAL")
            self.progress_var.set(
                f"Batch {batch} is waiting for approval: {annotated} annotated, {unannotated} intentionally unannotated."
            )
            self.action_buttons["annotate"].configure(state="disabled")
            self.action_buttons["upload"].configure(state="disabled")
            self.action_buttons["finish"].configure(text="Approve and continue")
            return

        self.action_buttons["finish"].configure(text="Finish annotation for batch")
        self.status_var.set(f"Project state: {state}")
        if batch is not None:
            self.progress_var.set(
                f"Batch {batch} - {state} | completed {done}/{catalog} | current counts: {counts}"
            )
        else:
            self.progress_var.set(f"Total catalogued: {catalog} | completed: {done}")

    def _run_action(self, label: str, func) -> None:
        self.active_task = label
        self.status_var.set(f"Running {label}...")
        try:
            func()
            self.log(f"Action complete: {label}")
        except Exception as exc:  # pragma: no cover - UI guardrail
            self.log(f"Action failed: {label}: {exc}")
            messagebox.showerror("Operation failed", str(exc))
        finally:
            self.active_task = None
            self.refresh_all()

    def _start_worker(self, label: str, func) -> None:
        if self.active_task is not None:
            messagebox.showwarning("Busy", f"Another operation is already running: {self.active_task}")
            return
        thread = threading.Thread(target=self._run_action, args=(label, func), daemon=True)
        thread.start()

    def download_images(self) -> None:
        def action() -> None:
            ok, errors = validate_config(read_config_file(self.config_path))
            if not ok:
                raise RuntimeError("\n".join(errors))
            if not health_check():
                raise RuntimeError("NAS is unavailable. The local batch is safe and will retry later.")
            code, output = run_script("prepare.sh")
            if code != 0:
                raise RuntimeError(output.strip() or "Download preparation failed.")
            code2, output2 = run_script("sync_now.sh")
            if code2 != 0:
                raise RuntimeError(output2.strip() or "Download did not complete successfully.")
            self.log(output2.strip() or "Download action invoked through manager sync.")
            status = query_status()
            self.log(f"Current manager status after download: {status}")
            if status.get("state") in {"DOWNLOADING", "ANNOTATING", "UPLOAD_PENDING", "AWAITING_APPROVAL", "REVIEW_REQUIRED"}:
                self.log("Batch is active and ready for the next workflow step.")
        self._start_worker("download", action)

    def upload_images(self) -> None:
        def action() -> None:
            ok, errors = validate_config(read_config_file(self.config_path))
            if not ok:
                raise RuntimeError("\n".join(errors))
            if not health_check():
                raise RuntimeError("NAS is unavailable. Upload was not started to protect the local batch.")
            status = query_status()
            if status.get("state") == "AWAITING_APPROVAL":
                self.log("Batch is waiting for approval before upload; the user must confirm the remaining unannotated images.")
                should_approve = messagebox.askyesno(
                    "Batch awaiting approval",
                    "This batch contains intentionally unannotated images.\n\n"
                    "Approve upload and continue, or keep the batch local for more annotation?",
                )
                self._approve_or_keep_batch("yes" if should_approve else "no")
                return
            code, output = run_script("sync_now.sh")
            if code != 0:
                raise RuntimeError(output.strip() or "Upload failed.")
            self.log(output.strip() or "Upload sync operation requested.")
            status = query_status()
            self.log(f"Upload status after manager sync: {status}")
        self._start_worker("upload", action)

    def start_annotation(self) -> None:
        def action() -> None:
            status = query_status()
            batch = status.get("batch")
            if batch is None:
                self.log("No active batch is ready. Running the manager to prepare one.")
                code, output = run_script("prepare.sh")
                if code != 0:
                    raise RuntimeError(output.strip() or "No batch is ready to annotate.")
                status = query_status()
                batch = status.get("batch")
            if batch is None:
                raise RuntimeError("No current batch exists. Download a batch before starting annotation.")
            root_dir = Path(self.config_vars["ROOT"].get().strip())
            active_batch_dir = root_dir / "current"
            if not active_batch_dir.exists() and active_batch_dir.is_symlink() is False:
                self.log("Current batch not found on disk; creating it via manager.")
                code, output = run_script("sync_now.sh")
                if code != 0:
                    raise RuntimeError(output.strip() or "The batch could not be prepared." )
            launch_script = build_xanylabeling_launch_script()
            args = build_xanylabeling_command(
                (read_config_file(self.config_path).get("XANYLABELING") or "xanylabeling"),
                str(root_dir / "current"),
                launch_script,
            )
            self.log(f"Launching XAnyLabeling in {root_dir / 'current'}")
            subprocess.Popen(args, cwd=str(root_dir / "current"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.log("XAnyLabeling was launched as a separate process.")
        self._start_worker("annotation", action)

    def _approve_or_keep_batch(self, choice: str) -> None:
        status = query_status()
        if status.get("state") not in {"AWAITING_APPROVAL", "REVIEW_REQUIRED"}:
            return
        choice = "yes" if choice == "yes" else "no"
        code, output = manager_runner("approve", choice)
        if code != 0:
            raise RuntimeError(output.strip() or f"Approval decision failed for {choice}.")
        self.log(f"User approval decision: {choice}")
        self.log(output.strip() or f"Batch approval set to {choice}.")

    def finish_batch(self) -> None:
        def action() -> None:
            status = query_status()
            if status.get("state") == "AWAITING_APPROVAL":
                should_approve = messagebox.askyesno(
                    "Batch awaiting approval",
                    "This batch has annotated images and intentionally unannotated images.\n\n"
                    "Approve the upload and continue to the next batch?\n\n"
                    "Choose No to keep the batch local for further editing.",
                )
                self._approve_or_keep_batch("yes" if should_approve else "no")
                return
            code, output = run_script("close_batch.sh")
            if code != 0:
                raise RuntimeError(output.strip() or "Batch finalization failed.")
            self.log(output.strip() or "Batch close request sent to the project manager.")
            status = query_status()
            self.log(f"Status after batch closure: {status}")
        self._start_worker("finish_batch", action)

    def complete_project(self) -> None:
        def action() -> None:
            status = query_status()
            if status.get("batch") is not None and status.get("state") not in {"SYNCED", "CLEANED", "DONE", "IDLE"}:
                raise RuntimeError("Unfinished work remains. The project is not safe to finalize yet.")
            self.log("Project completion requested: unfinished work checks passed.")
            messagebox.showinfo("Project complete", "All visible work is complete or safely preserved. No local batch was deleted.")
        self._start_worker("project_complete", action)


def main() -> None:
    app = AnnotationDesktopApp()
    app.mainloop()


if __name__ == "__main__":
    main()
