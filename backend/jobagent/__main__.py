"""Entry point.

Desktop (default):  python -m jobagent
Headless server:    python -m jobagent --server [--port 8765]   (development / troubleshooting)

The desktop mode starts the local API on 127.0.0.1 with a random port and a random
per-launch token, then opens a native window (WKWebView on macOS, WebView2 on Windows).
Closing the window stops background work cleanly.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import secrets
import socket
import sys
import threading
import time
from pathlib import Path

from . import APP_NAME, __version__
from .config import Paths, default_paths

log = logging.getLogger("jobagent")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class InstanceLock:
    """Cross-platform single-instance lock using an OS file lock."""

    def __init__(self, path: Path):
        self.path = path
        self.fh = None

    def acquire(self) -> bool:
        self.fh = open(self.path, "a+")
        try:
            if sys.platform == "win32":
                import msvcrt

                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False


def _info_file(paths: Paths) -> Path:
    return paths.root / ".instance.json"


def run_server_thread(paths: Paths, port: int, token: str, dev: bool = False):
    import uvicorn

    from .api.app import create_app
    from .core import App, setup_logging

    setup_logging(paths)
    hosts = {"127.0.0.1", "localhost"}
    api = create_app(lambda: App(paths), token, allowed_hosts=hosts)
    config = uvicorn.Config(api, host="127.0.0.1", port=port, log_level="warning", access_log=False, lifespan="on")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, name="api-server", daemon=True)
    t.start()
    for _ in range(300):
        if server.started:
            break
        time.sleep(0.05)
    return server, t


def _ensure_std_streams() -> None:
    """Windowed (no-console) builds on Windows start with sys.stdout/stderr = None; any print would crash."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    _ensure_std_streams()
    ap = argparse.ArgumentParser(prog="jobagent", description=f"{APP_NAME} {__version__}")
    ap.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    ap.add_argument("--server", action="store_true", help="run headless API server only")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--data-dir", type=str, default=None)
    ap.add_argument("--debug", action="store_true")
    args = ap.parse_args(argv)
    if args.data_dir:
        os.environ["JOBAGENT_DATA_DIR"] = args.data_dir
    paths = default_paths()
    paths.ensure()

    lock = InstanceLock(paths.lock_file)
    if not lock.acquire():
        # Another instance owns the data folder: just open a window onto it.
        try:
            info = json.loads(_info_file(paths).read_text())
            if args.server:
                print(f"Already running at {info['url']}")
                return 0
            import webview

            webview.create_window(APP_NAME, f"{info['url']}?token={info['token']}", width=1360, height=880, min_size=(1000, 680))
            webview.start()
            return 0
        except (OSError, ValueError, KeyError):
            print("JobHunt Agent is already running.", file=sys.stderr)
            return 1

    token = os.environ.get("JOBAGENT_DEV_TOKEN") if args.server and os.environ.get("JOBAGENT_DEV_TOKEN") else secrets.token_urlsafe(32)
    port = args.port or (8765 if args.server else _free_port())
    server, thread = run_server_thread(paths, port, token)
    if not server.started:
        print("Failed to start the local service. See logs in " + str(paths.logs), file=sys.stderr)
        return 1
    url = f"http://127.0.0.1:{port}/"
    info = _info_file(paths)
    info.write_text(json.dumps({"url": url, "token": token, "pid": os.getpid()}))
    try:
        os.chmod(info, 0o600)
    except OSError:
        pass

    try:
        if args.server:
            print(f"{APP_NAME} API running at {url}  (token: {token})")
            try:
                while thread.is_alive():
                    time.sleep(0.5)
            except KeyboardInterrupt:
                pass
        else:
            import webview

            webview.create_window(APP_NAME, f"{url}?token={token}", width=1360, height=880, min_size=(1000, 680),
                                  background_color="#0f1115", text_select=True)
            webview.start(debug=args.debug, private_mode=False, storage_path=str(paths.root / "webview"))
    finally:
        server.should_exit = True
        thread.join(timeout=15)
        try:
            info.unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
