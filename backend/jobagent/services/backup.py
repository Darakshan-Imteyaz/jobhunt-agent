"""Backup / restore (zip of a consistent SQLite snapshot + resume files) and JSON/CSV export/import."""
from __future__ import annotations

import csv
import io
import json
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from .. import __version__
from ..config import Paths
from ..db import Database, utcnow

MANIFEST = "jobagent-backup.json"


def create_backup(db: Database, paths: Paths, dest: Path | None = None) -> Path:
    paths.backups.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = dest or paths.backups / f"jobhunt-backup-{stamp}.zip"
    with tempfile.TemporaryDirectory() as td:
        snap = Path(td) / "db.sqlite3"
        db.backup_to(snap)
        with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.write(snap, "db.sqlite3")
            for f in paths.resumes.glob("*"):
                if f.is_file():
                    z.write(f, f"resumes/{f.name}")
            z.writestr(MANIFEST, json.dumps({"app": "JobHunt Agent", "version": __version__, "created_at": utcnow(),
                                             "note": "Credentials (API keys) are stored in the OS keychain and are not included."}))
    return dest


def validate_backup(path: Path) -> dict:
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            if MANIFEST not in names or "db.sqlite3" not in names:
                raise ValueError("Not a JobHunt Agent backup file")
            for n in names:
                if n.startswith("/") or ".." in Path(n).parts:
                    raise ValueError("Unsafe path inside backup")
            if sum(i.file_size for i in z.infolist()) > 4 * 1024 ** 3:
                raise ValueError("Backup is unreasonably large")
            manifest = json.loads(z.read(MANIFEST))
            with tempfile.TemporaryDirectory() as td:
                z.extract("db.sqlite3", td)
                con = sqlite3.connect(Path(td) / "db.sqlite3")
                try:
                    if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                        raise ValueError("Database inside backup is corrupted")
                    con.execute("SELECT COUNT(*) FROM jobs").fetchone()
                finally:
                    con.close()
            return manifest
    except zipfile.BadZipFile as e:
        raise ValueError("Backup file is not a valid zip") from e


def restore_backup(app, path: Path) -> dict:
    """Validates, snapshots the current data (safety backup), then replaces DB + resumes."""
    manifest = validate_backup(path)
    safety = create_backup(app.db, app.paths, app.paths.backups / f"before-restore-{datetime.now():%Y%m%d-%H%M%S}.zip")
    paths: Paths = app.paths
    with zipfile.ZipFile(path) as z, tempfile.TemporaryDirectory() as td:
        z.extractall(td)
        new_db = Path(td) / "db.sqlite3"
        app.db.close()
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(paths.db) + suffix)
            if p.exists():
                p.unlink()
        shutil.copy2(new_db, paths.db)
        res_dir = Path(td) / "resumes"
        if res_dir.exists():
            for f in paths.resumes.glob("*"):
                f.unlink()
            for f in res_dir.glob("*"):
                shutil.copy2(f, paths.resumes / f.name)
    app.reopen_db()
    # resume paths inside the DB may point to another machine's folder
    for r in app.db.all("SELECT id, stored_path FROM resumes"):
        app.db.update("resumes", r["id"], {"stored_path": str(paths.resumes / Path(r["stored_path"]).name)})
    return {"restored": True, "manifest": manifest, "safety_backup": str(safety)}


# ------------------------------------------------------------------------ export / import

EXPORT_TABLES = ["profiles", "search_profiles", "companies", "jobs", "job_sources", "job_status_history", "applications",
                 "application_events", "contacts", "notifications"]


def export_json(db: Database) -> bytes:
    data = {"format": "jobhunt-export", "version": 1, "exported_at": utcnow(), "tables": {}}
    for t in EXPORT_TABLES:
        rows = db.all(f"SELECT * FROM {t}")
        if t == "jobs":
            for r in rows:
                r.pop("description_html", None)
        if t == "job_sources":
            for r in rows:
                r.pop("raw_json", None)
        data["tables"][t] = rows
    return json.dumps(data, ensure_ascii=False, default=str).encode()


def export_jobs_csv(db: Database) -> bytes:
    rows = db.all("""SELECT j.id, j.title, j.company_name, j.location_text, j.work_mode, j.employment_type, j.experience_min, j.experience_max,
                     j.salary_min, j.salary_max, j.salary_currency, j.match_score, j.status, j.primary_source, j.apply_url, j.posted_at,
                     j.first_seen_at, j.last_seen_at, a.status AS application_status, a.applied_at, a.notes
                     FROM jobs j LEFT JOIN applications a ON a.job_id = j.id WHERE j.hidden = 0 ORDER BY j.first_seen_at DESC""")
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()) if rows else ["id"])
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue().encode("utf-8-sig")


def import_json(db: Database, payload: bytes) -> dict:
    """Merge an export into this database. Jobs are matched by source identity, so importing
    the same file twice does not duplicate anything; user application data is merged."""
    from ..dedup.engine import Ingestor
    from ..models import RawJob
    from ..pipeline.normalize import normalize

    data = json.loads(payload)
    if data.get("format") != "jobhunt-export":
        raise ValueError("Not a JobHunt Agent export file")
    t = data.get("tables", {})
    jobs = {j["id"]: j for j in t.get("jobs", [])}
    srcs_by_job: dict[int, list] = {}
    for s in t.get("job_sources", []):
        srcs_by_job.setdefault(s["job_id"], []).append(s)
    ing = Ingestor(db)
    id_map: dict[int, int] = {}
    stats = {"jobs_new": 0, "jobs_merged": 0, "applications": 0, "profiles": 0}
    for old_id, j in jobs.items():
        srcs = srcs_by_job.get(old_id) or [{"source": j.get("primary_source") or "import", "source_job_id": f"import:{old_id}", "url": j.get("apply_url")}]
        target = None
        for s in srcs:
            raw = RawJob(source=s["source"], source_job_id=s["source_job_id"], title=j["title"], url=s.get("url"), apply_url=s.get("apply_url") or j.get("apply_url"),
                         company=j.get("company_name"), location=j.get("location_text"), description=j.get("description") or "",
                         posted_at=j.get("posted_at"), employment_type=j.get("employment_type"), work_mode=j.get("work_mode"),
                         requisition_id=j.get("requisition_id"), kind=j.get("kind") or "job", author_name=j.get("author_name"),
                         author_url=j.get("author_url"), completeness=j.get("data_completeness") or "full", live_listing=False)
            r = ing.ingest(normalize(raw))
            target = target or r.job_id
            if r.outcome == "new":
                stats["jobs_new"] += 1
            else:
                stats["jobs_merged"] += 1
        id_map[old_id] = target
        if j.get("status") in ("closed", "expired", "unavailable"):
            cur = db.one("SELECT status FROM jobs WHERE id = ?", (target,))
            if cur and cur["status"] in ("unknown",):
                db.update("jobs", target, {"status": j["status"], "status_reason": f"imported: {j.get('status_reason') or ''}"})
    now = utcnow()
    for a in t.get("applications", []):
        jid = id_map.get(a["job_id"])
        if not jid:
            continue
        existing = db.one("SELECT * FROM applications WHERE job_id = ?", (jid,))
        if existing:
            if a.get("notes") and a["notes"] not in existing["notes"]:
                db.update("applications", existing["id"], {"notes": (existing["notes"] + "\n\n" + a["notes"]).strip(), "updated_at": now})
            continue
        db.insert("applications", {k: a.get(k) for k in ("status", "notes", "applied_at", "interview_at", "follow_up_at", "recruiter_name",
                                                          "recruiter_email", "recruiter_url", "application_url")} |
                  {"job_id": jid, "notes": a.get("notes") or "", "status": a.get("status") or "interested", "created_at": a.get("created_at") or now,
                   "updated_at": now})
        stats["applications"] += 1
    if not db.scalar("SELECT COUNT(*) FROM profiles"):
        for p in t.get("profiles", []):
            db.insert("profiles", {"resume_id": None, "data_json": p["data_json"], "version": p.get("version", 1),
                                   "is_active": p.get("is_active", 0), "created_at": p.get("created_at") or now, "updated_at": now})
            stats["profiles"] += 1
    return stats
