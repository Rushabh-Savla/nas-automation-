"""
Configuration loader for the NAS Data Annotation Local Agent.
Reads settings from config.env and environment variables.
"""
from __future__ import annotations

import os
import platform
import socket
import uuid
from dataclasses import dataclass
from pathlib import Path


def _parse_env_file(filepath: Path) -> dict[str, str]:
    """Parse shell-style KEY=VALUE env file."""
    values: dict[str, str] = {}
    if not filepath.exists():
        return values

    for line in filepath.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            values[k] = v
    return values


@dataclass
class AgentConfig:
    api_base_url: str
    username: str
    password: str
    token: str | None
    device_key: str
    hostname: str
    os_info: str
    root_dir: Path
    batches_dir: Path
    current_symlink: Path
    state_db_path: Path
    annotation_stable_seconds: int
    heartbeat_interval_seconds: int
    poll_interval_seconds: int
    xanylabeling_bin: str
    rclone_bin: str
    remote_name: str
    dataset_path: str

    @classmethod
    def load(cls, config_path: Path | None = None) -> AgentConfig:
        if config_path is None:
            # Default to repo root / config.env
            config_path = Path(__file__).resolve().parent.parent.parent / "config.env"

        file_vals = _parse_env_file(config_path)

        def get(k: str, default: str = "") -> str:
            return os.environ.get(k, file_vals.get(k, default))

        root_str = get("ROOT", str(Path.cwd()))
        root_dir = Path(root_str)

        batches_dir = root_dir / "batches"
        current_symlink = root_dir / "current"
        state_dir = root_dir / "state"
        state_dir.mkdir(parents=True, exist_ok=True)
        state_db_path = state_dir / "agent_state.db"

        # Stable device key: load from state/device.key or generate one
        dev_key_file = state_dir / "device.key"
        if dev_key_file.exists():
            device_key = dev_key_file.read_text().strip()
        else:
            device_key = get("DEVICE_KEY", f"{socket.gethostname()}-{uuid.uuid4().hex[:12]}")
            try:
                dev_key_file.write_text(device_key)
            except Exception:
                pass

        hostname = socket.gethostname()
        os_info = f"{platform.system()} {platform.release()} ({platform.machine()})"

        return cls(
            api_base_url=get("API_BASE_URL", "http://127.0.0.1:8000/api/v1"),
            username=get("AGENT_USERNAME", "annotator_test"),
            password=get("AGENT_PASSWORD", "annotator_pass123"),
            token=get("AGENT_TOKEN") or None,
            device_key=device_key,
            hostname=hostname,
            os_info=os_info,
            root_dir=root_dir,
            batches_dir=batches_dir,
            current_symlink=current_symlink,
            state_db_path=state_db_path,
            annotation_stable_seconds=int(get("ANNOTATION_STABLE_SECONDS", "15")),
            heartbeat_interval_seconds=int(get("HEARTBEAT_INTERVAL_SECONDS", "30")),
            poll_interval_seconds=int(get("SYNC_POLL_SECONDS", "5")),
            xanylabeling_bin=get("XANYLABELING", "xanylabeling"),
            rclone_bin=get("RCLONE_BIN", "rclone"),
            remote_name=get("REMOTE", "annotation_nas"),
            dataset_path=get("DATASET", ""),
        )
