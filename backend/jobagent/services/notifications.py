"""In-app notifications (deduplicated by key) + optional native desktop notifications."""
from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import threading

from ..db import Database, utcnow

log = logging.getLogger(__name__)

TYPES = {
    "new_jobs": "New matching jobs",
    "high_match": "High-match opportunities",
    "status_change": "Saved/applied job status changes",
    "broken_link": "Broken application links",
    "scan_complete": "Scan completed",
    "source_failure": "Source failures",
    "contact_found": "Recruiter/contact discoveries",
    "follow_up": "Follow-up reminders",
}
DEFAULT_PREFS = {
    "in_app": {t: True for t in TYPES} | {"scan_complete": False},
    "desktop": {"new_jobs": True, "high_match": True, "status_change": True, "follow_up": True, "broken_link": False,
                "scan_complete": False, "source_failure": False, "contact_found": False},
    "min_score_new": 50,
    "high_match_score": 80,
}


def prefs(db: Database) -> dict:
    p = db.get_setting("notification_prefs") or {}
    out = {**DEFAULT_PREFS, **p}
    out["in_app"] = {**DEFAULT_PREFS["in_app"], **(p.get("in_app") or {})}
    out["desktop"] = {**DEFAULT_PREFS["desktop"], **(p.get("desktop") or {})}
    return out


def notify(db: Database, ntype: str, title: str, body: str = "", job_id: int | None = None, dedupe_key: str | None = None) -> bool:
    """Returns True if a new notification was created (False if duplicate or disabled)."""
    p = prefs(db)
    key = dedupe_key or f"{ntype}:{job_id}:{title}"
    created = False
    if p["in_app"].get(ntype, True):
        cur = db.execute(
            "INSERT OR IGNORE INTO notifications(type, title, body, job_id, dedupe_key, created_at) VALUES (?,?,?,?,?,?)",
            (ntype, title[:200], body[:1000], job_id, key, utcnow()),
        )
        created = cur.rowcount > 0
    else:
        # still record the key so a later enable doesn't replay old events
        created = db.scalar("SELECT 1 FROM notifications WHERE dedupe_key = ?", (key,)) is None
    if created and p["desktop"].get(ntype) and not db.get_setting("desktop_notifications_muted", False):
        desktop_notify(title, body)
    return created


def desktop_notify(title: str, body: str) -> None:
    def run():
        try:
            if sys.platform == "darwin":
                esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')[:240]  # noqa: E731
                subprocess.run(["osascript", "-e", f'display notification "{esc(body)}" with title "{esc(title)}"'],
                               timeout=10, check=False, capture_output=True)
            elif sys.platform == "win32":
                try:
                    from windows_toasts import Toast, WindowsToaster  # type: ignore

                    t = Toast()
                    t.text_fields = [title, body]
                    WindowsToaster("JobHunt Agent").show_toast(t)
                except ImportError:
                    log.info("windows-toasts not installed; desktop notification skipped")
            elif shutil.which("notify-send"):
                subprocess.run(["notify-send", title, body], timeout=10, check=False)
        except Exception as e:  # noqa: BLE001 - notifications must never break the app
            log.warning("desktop notification failed: %s", e)

    threading.Thread(target=run, daemon=True).start()
