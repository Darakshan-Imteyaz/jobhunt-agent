"""Entry point used by the Android app (called from Kotlin via Chaquopy).

Starts the same local API + bundled UI as the desktop app, bound to 127.0.0.1 on a random
free port with a random per-launch token. The Android WebView then loads
``http://127.0.0.1:<port>/?token=<token>``. Everything stays on the device.
"""
from __future__ import annotations

import os
import secrets
import threading
import time

_server = None
_info: dict | None = None
_lock = threading.Lock()


def start(data_dir: str, export_dir: str = "") -> str:
    """Start once per process; returns "port|token". Safe to call again (e.g. Activity recreated)."""
    global _server, _info
    with _lock:
        if _info and _server is not None and not _server.should_exit:
            return f"{_info['port']}|{_info['token']}"
        os.environ["JOBAGENT_PLATFORM"] = "android"
        os.environ["JOBAGENT_DATA_DIR"] = data_dir
        os.environ["JOBAGENT_NO_KEYRING"] = "1"
        if export_dir:
            os.environ["JOBAGENT_EXPORT_DIR"] = export_dir
        os.environ.setdefault("JOBAGENT_HTTP_CONCURRENCY", "3")

        from .__main__ import _free_port, run_server_thread
        from .config import default_paths

        paths = default_paths()
        paths.ensure()
        token = secrets.token_urlsafe(32)
        port = _free_port()
        server, _thread = run_server_thread(paths, port, token)
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.05)
        if not server.started:
            raise RuntimeError(f"local service failed to start; see logs in {paths.logs}")
        _server = server
        _info = {"port": port, "token": token}
        return f"{port}|{token}"


def stop() -> None:
    global _server, _info
    with _lock:
        if _server is not None:
            _server.should_exit = True
        _server = None
        _info = None
