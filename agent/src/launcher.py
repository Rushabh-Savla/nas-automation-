"""
Workspace manager and X-AnyLabeling desktop-session launcher.
Preserves existing ROOT/current -> batches/batch_NNNNNN directory convention.
"""
from __future__ import annotations

import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any


class WorkspaceLauncher:
    def __init__(self, root_dir: Path, batches_dir: Path, current_symlink: Path):
        self.root_dir = root_dir
        self.batches_dir = batches_dir
        self.current_symlink = current_symlink
        self.batches_dir.mkdir(parents=True, exist_ok=True)

    def prepare_workspace_batch(self, assignment_id: int) -> Path:
        """Create batches/batch_NNNNNN and atomic link to ROOT/current."""
        batch_folder_name = f"batch_{assignment_id:06d}"
        target_dir = self.batches_dir / batch_folder_name
        target_dir.mkdir(parents=True, exist_ok=True)

        # Update symlink / junction
        if self.current_symlink.is_symlink() or self.current_symlink.is_file():
            self.current_symlink.unlink(missing_ok=True)
        elif self.current_symlink.is_dir():
            # Directory or junction on Windows
            if platform.system() == "Windows":
                try:
                    subprocess.run(f'rmdir "{self.current_symlink}"', shell=True, check=False)
                except Exception:
                    pass
            else:
                try:
                    self.current_symlink.unlink(missing_ok=True)
                except Exception:
                    pass

        # Create link
        if platform.system() == "Windows":
            # Directory junction on Windows
            subprocess.run(
                f'mklink /J "{self.current_symlink}" "{target_dir}"',
                shell=True,
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            # Atomic symlink on Linux
            tmp_link = self.root_dir / f".current_tmp_{os.getpid()}"
            os.symlink(target_dir, tmp_link)
            os.replace(tmp_link, self.current_symlink)

        return target_dir

    def launch_xanylabeling(self, binary_path: str = "xanylabeling") -> subprocess.Popen | None:
        """Launch X-AnyLabeling pointing to current working directory."""
        work_dir = self.current_symlink if self.current_symlink.exists() else self.root_dir
        try:
            proc = subprocess.Popen(
                [binary_path, str(work_dir)],
                cwd=str(work_dir),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return proc
        except FileNotFoundError:
            return None
