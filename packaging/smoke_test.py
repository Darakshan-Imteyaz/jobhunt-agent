"""Smoke-test a packaged JobHunt Agent executable (used in CI on macOS and Windows).

Starts the packaged app in headless --server mode with a throw-away data folder and checks that
the local API, the bundled UI and the database work, then stops it.

    python packaging/smoke_test.py <path-to-executable>
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

PORT = 8799
TOKEN = "smoke-test-token"


def get(path: str, auth: bool = True):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", headers={"X-Agent-Token": TOKEN} if auth else {})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status, r.read()


def main(exe: str) -> int:
    data = tempfile.mkdtemp(prefix="jobagent-smoke-")
    env = {**os.environ, "JOBAGENT_DEV_TOKEN": TOKEN, "JOBAGENT_NO_KEYRING": "1"}
    proc = subprocess.Popen([exe, "--server", "--port", str(PORT), "--data-dir", data], env=env)
    try:
        for _ in range(90):
            try:
                status, body = get("/api/health")
                if status == 200:
                    break
            except OSError:
                time.sleep(1)
        else:
            print("FAIL: API did not start within 90 s")
            return 1
        checks = {
            "health": json.loads(get("/api/health")[1])["ok"] is True,
            "bootstrap": "version" in json.loads(get("/api/bootstrap")[1]),
            "ui": b'<div id="root">' in get("/", auth=False)[1],
            "sources": len(json.loads(get("/api/sources")[1])) >= 20,
            "taxonomy": len(json.loads(get("/api/taxonomy")[1])["skills"]) > 100,
            "database": os.path.exists(os.path.join(data, "jobagent.sqlite3")),
        }
        try:
            get("/api/dashboard", auth=False)
            checks["auth_required"] = False
        except urllib.error.HTTPError as e:
            checks["auth_required"] = e.code == 401
        for k, v in checks.items():
            print(f"{'PASS' if v else 'FAIL'}: {k}")
        return 0 if all(checks.values()) else 1
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
