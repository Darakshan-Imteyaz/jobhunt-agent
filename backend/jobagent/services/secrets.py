"""Credential storage: OS keychain (macOS Keychain / Windows Credential Manager) via keyring,
falling back to a user-only (0600) JSON file when no keychain backend is available.
Secrets are never stored in the SQLite database or returned to the UI."""
from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path

log = logging.getLogger(__name__)
SERVICE = "JobHuntAgent"


class SecretStore:
    def __init__(self, fallback_file: Path, use_keyring: bool = True):
        self.fallback_file = fallback_file
        self._lock = threading.Lock()
        self._kr = None
        if use_keyring and os.environ.get("JOBAGENT_NO_KEYRING") != "1":
            try:
                import keyring
                from keyring.backends import fail

                if not isinstance(keyring.get_keyring(), fail.Keyring):
                    self._kr = keyring
            except Exception:  # noqa: BLE001 - any backend problem -> fallback
                self._kr = None

    @property
    def backend(self) -> str:
        return "os-keychain" if self._kr else "local-file"

    def _read_file(self) -> dict:
        try:
            return json.loads(self.fallback_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _write_file(self, data: dict) -> None:
        tmp = self.fallback_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.fallback_file)

    def get(self, name: str) -> str | None:
        with self._lock:
            if self._kr:
                try:
                    v = self._kr.get_password(SERVICE, name)
                    if v is not None:
                        return v
                except Exception as e:  # noqa: BLE001
                    log.warning("keychain read failed: %s", e)
            return self._read_file().get(name)

    def set(self, name: str, value: str | None) -> None:
        with self._lock:
            if self._kr:
                try:
                    if value:
                        self._kr.set_password(SERVICE, name, value)
                    else:
                        try:
                            self._kr.delete_password(SERVICE, name)
                        except Exception:  # noqa: BLE001
                            pass
                    data = self._read_file()
                    if name in data:
                        data.pop(name)
                        self._write_file(data)
                    return
                except Exception as e:  # noqa: BLE001
                    log.warning("keychain write failed, using local file: %s", e)
            data = self._read_file()
            if value:
                data[name] = value
            else:
                data.pop(name, None)
            self._write_file(data)

    def has(self, name: str) -> bool:
        return bool(self.get(name))
