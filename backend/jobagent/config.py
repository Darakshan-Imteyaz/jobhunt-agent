"""Filesystem locations and process-wide configuration."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_data_dir

from . import APP_ID


@dataclass(frozen=True)
class Paths:
    root: Path

    @property
    def db(self) -> Path:
        return self.root / "jobagent.sqlite3"

    @property
    def resumes(self) -> Path:
        return self.root / "resumes"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def secrets_file(self) -> Path:
        return self.root / ".secrets.json"

    @property
    def lock_file(self) -> Path:
        return self.root / ".instance.lock"

    def ensure(self) -> None:
        for p in (self.root, self.resumes, self.logs, self.backups):
            p.mkdir(parents=True, exist_ok=True)
            try:
                os.chmod(p, 0o700)
            except OSError:
                pass


def default_paths() -> Paths:
    override = os.environ.get("JOBAGENT_DATA_DIR")
    root = Path(override) if override else Path(user_data_dir(APP_ID, appauthor=False))
    return Paths(root)


MAX_RESUME_BYTES = 10 * 1024 * 1024

# True inside the Android app (Chaquopy). sys.getandroidapilevel exists on all Android Python builds.
IS_ANDROID = os.environ.get("JOBAGENT_PLATFORM") == "android" or hasattr(__import__("sys"), "getandroidapilevel")
