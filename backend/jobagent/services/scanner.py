"""Scan orchestration: connectors -> normalise -> filter -> dedup/ingest -> score -> enrich -> notify.

* One scan at a time (asyncio lock + persisted DB lock with heartbeat, recovered after crashes).
* Every source runs in its own error boundary with a timeout; one failure never stops the scan.
* Ingestion is transactional and idempotent, so interrupted or repeated scans can't duplicate jobs.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone

from ..connectors.base import Connector, FetchContext
from ..db import Database, dumps, loads, utcnow
from ..dedup.engine import Ingestor
from ..matching.scorer import Scorer, passes_filters, profile_match
from ..models import FetchResult
from ..pipeline.normalize import normalize
from ..util.http import FetchError, RateLimited
from ..util.text import iso_to_dt
from . import search_profiles
from .contacts import contacts_from_text, save_contact
from .monitor import close_missing_from_boards
from .notifications import notify, prefs as notif_prefs
from .quality import assess, repeated_listing_flag
from .sources import credentials_for, due, record_attempt

log = logging.getLogger(__name__)

SOURCE_TIMEOUT = 600
USER_IMPORTED = {"manual_import", "url_import"}  # jobs the user added themselves are always shown
LOCK_STALE = timedelta(minutes=10)


class ScanBusy(RuntimeError):
    pass


class Scanner:
    def __init__(self, app):
        self.app = app
        self.db: Database = app.db
        self._lock = asyncio.Lock()
        self.current: dict | None = None
        self.cancel_event = asyncio.Event()
        self.owner = uuid.uuid4().hex

    # ------------------------------------------------------------------ locking
    def _acquire_db_lock(self) -> bool:
        now = datetime.now(timezone.utc)
        with self.db.transaction():
            row = self.db.one("SELECT * FROM locks WHERE name = 'scan'")
            if row:
                hb = iso_to_dt(row["heartbeat_at"])
                if row["owner"] != self.owner and hb and now - hb < LOCK_STALE:
                    return False
                self.db.execute("DELETE FROM locks WHERE name = 'scan'")
            ts = utcnow()
            self.db.execute("INSERT INTO locks(name, owner, acquired_at, heartbeat_at) VALUES ('scan', ?, ?, ?)", (self.owner, ts, ts))
        return True

    def _heartbeat(self, scan_id: int) -> None:
        ts = utcnow()
        self.db.execute("UPDATE locks SET heartbeat_at = ? WHERE name = 'scan' AND owner = ?", (ts, self.owner))
        self.db.execute("UPDATE scan_runs SET heartbeat_at = ? WHERE id = ?", (ts, scan_id))

    def _release_db_lock(self) -> None:
        self.db.execute("DELETE FROM locks WHERE name = 'scan' AND owner = ?", (self.owner,))

    @staticmethod
    def recover(db: Database) -> int:
        """Called on startup: mark scans left 'running' by a crash/shutdown as interrupted."""
        n = db.execute("UPDATE scan_runs SET status = 'interrupted', finished_at = COALESCE(heartbeat_at, started_at) "
                       "WHERE status = 'running'").rowcount
        db.execute("DELETE FROM locks WHERE name = 'scan'")
        return n

    @property
    def running(self) -> bool:
        return self._lock.locked()

    def cancel(self) -> None:
        self.cancel_event.set()

    # ------------------------------------------------------------------ scan
    async def run(self, search_profile_id: int | None = None, trigger: str = "manual", only_sources: list[str] | None = None) -> int:
        if self._lock.locked():
            raise ScanBusy("A scan is already running")
        async with self._lock:
            if not self._acquire_db_lock():
                raise ScanBusy("Another scan holds the lock")
            self.cancel_event = asyncio.Event()
            sp = search_profiles.get(self.db, search_profile_id)
            scan_id = self.db.insert("scan_runs", {"search_profile_id": sp["id"], "trigger": trigger, "status": "running",
                                                   "started_at": utcnow(), "heartbeat_at": utcnow()})
            self.current = {"scan_id": scan_id, "search_profile": sp["name"], "started": time.time(), "sources": {}, "phase": "starting"}
            log_lines: list[dict] = []
            totals = {"fetched": 0, "new_jobs": 0, "duplicates": 0, "filtered_out": 0, "errors": 0}
            status = "completed"
            try:
                await self._run(scan_id, sp, trigger, only_sources, log_lines, totals)
                if self.cancel_event.is_set():
                    status = "cancelled"
                elif totals["errors"]:
                    status = "partial"
            except Exception as e:  # noqa: BLE001
                log.exception("scan %s failed", scan_id)
                status = "failed"
                log_lines.append({"t": utcnow(), "level": "error", "msg": f"Scan failed: {e}"})
            finally:
                self.db.update("scan_runs", scan_id, {"status": status, "finished_at": utcnow(), "log_json": dumps(log_lines[-500:]), **totals})
                if status in ("completed", "partial"):
                    self.db.update("search_profiles", sp["id"], {"last_run_at": utcnow()})
                self._release_db_lock()
                self.current = None
            if status in ("completed", "partial"):
                notify(self.db, "scan_complete", f"Scan finished: {totals['new_jobs']} new job(s)",
                       f"{totals['fetched']} fetched, {totals['duplicates']} already known, {totals['errors']} source error(s)",
                       None, f"scan:{scan_id}")
            return scan_id

    async def _run(self, scan_id: int, sp: dict, trigger: str, only_sources, log_lines: list, totals: dict) -> None:
        app = self.app
        profile = app.profiles.active() or {}
        prefs = search_profiles.effective_prefs(sp["prefs"], profile)  # profile basics: titles, region, experience, exclusions
        roles = prefs["roles"]
        if not roles:
            log_lines.append({"t": utcnow(), "level": "warn", "msg": "No target roles set — add roles in your profile or search preferences."})
        extra_kw = prefs.get("keywords") or []
        watched = self.db.all("SELECT id, name, ats_type, ats_token, careers_url FROM companies WHERE watched >= 1")
        manual = trigger != "schedule"
        tasks = []
        sem = asyncio.Semaphore(int(self.db.get_setting("source_concurrency", 3) or 3))
        for cid, conn in app.connectors.items():
            if only_sources and cid not in only_sources:
                continue
            if not conn.info.implemented or conn.info.scan_mode != "scan":
                continue
            row = self.db.one("SELECT enabled, config_json FROM sources WHERE id = ?", (cid,))
            if not row or (not row["enabled"] and not only_sources):
                continue
            tasks.append(self._run_source(scan_id, conn, loads(row["config_json"], {}), roles, prefs, extra_kw, watched,
                                          manual, sem, log_lines, totals, profile))
        self.current["phase"] = "fetching"
        await asyncio.gather(*tasks)
        if self.cancel_event.is_set():
            return
        self.current["phase"] = "researching companies"
        await self._post_enrich(scan_id, log_lines)

    async def _run_source(self, scan_id, conn: Connector, config: dict, roles, prefs, extra_kw, watched, manual, sem,
                          log_lines, totals, profile) -> None:
        sid = conn.info.id
        started = utcnow()

        def log_(msg, level="info"):
            log_lines.append({"t": utcnow(), "level": level, "source": sid, "msg": msg})

        ctx = FetchContext(http=self.app.http, roles=roles, prefs=prefs, config=config, credentials=credentials_for(self.app.secrets, conn),
                           limit=int(config.get("limit") or self.db.get_setting("per_source_limit", 200) or 200), log=log_,
                           cancel=self.cancel_event, extra_keywords=extra_kw, watched_companies=watched)
        need = conn.needs_config(ctx)
        if need:
            self.db.insert("scan_source_runs", {"scan_id": scan_id, "source": sid, "status": "needs_config", "error": need,
                                                "started_at": started, "finished_at": utcnow()})
            self.db.update("sources", sid, {"status": "needs_config", "last_error": need})
            return
        ok, why = due(self.db, conn, manual)
        if not ok:
            self.db.insert("scan_source_runs", {"scan_id": scan_id, "source": sid, "status": "skipped", "error": why,
                                                "started_at": started, "finished_at": utcnow()})
            return
        async with sem:
            if self.cancel_event.is_set():
                return
            self.current["sources"][sid] = "fetching"
            res: FetchResult | None = None
            err = None
            rl = None
            try:
                res = await asyncio.wait_for(conn.fetch(ctx), timeout=SOURCE_TIMEOUT)
            except asyncio.TimeoutError:
                err = f"timed out after {SOURCE_TIMEOUT}s"
            except RateLimited as e:
                err, rl = str(e), max(15, int((e.retry_after or 900) / 60))
            except FetchError as e:
                err = str(e)
            except Exception as e:  # noqa: BLE001 - isolate any connector bug
                log.exception("connector %s crashed", sid)
                err = f"{e.__class__.__name__}: {e}"
            if err or res is None or res.status == "failed":
                msg = err or (res.error if res else "failed")
                totals["errors"] += 1
                log_(f"failed: {msg}", "error")
                record_attempt(self.db, sid, ok=False, status="failing", error=msg, rate_limited_minutes=rl)
                self.db.insert("scan_source_runs", {"scan_id": scan_id, "source": sid, "status": "failed", "error": msg,
                                                    "started_at": started, "finished_at": utcnow()})
                if (self.db.scalar("SELECT consecutive_failures FROM sources WHERE id = ?", (sid,)) or 0) in (3, 10):
                    notify(self.db, "source_failure", f"{conn.info.name} keeps failing", msg, None, f"srcfail:{sid}:{utcnow()[:10]}")
                self.current["sources"][sid] = "failed"
                return
            self.current["sources"][sid] = f"processing {len(res.jobs)}"
            stats = await asyncio.to_thread(self._ingest_batch, scan_id, res, prefs, profile)
            for w in res.warnings[:20]:
                log_(w, "warn")
            if res.board_listings:
                closed = await asyncio.to_thread(close_missing_from_boards, self.db, sid, res.board_listings)
                if closed:
                    log_(f"{closed} job(s) closed: no longer on official boards")
            if res.discovered_boards:
                added = self._register_boards(res.discovered_boards)
                if added:
                    log_(f"discovered {added} new company career board(s)")
            for k in ("fetched", "new_jobs", "duplicates", "filtered_out"):
                totals[k] += stats[k]
            status = "degraded" if res.status == "partial" else "working"
            record_attempt(self.db, sid, ok=True, status=status, fetched=stats["fetched"], new=stats["new_jobs"], dup=stats["duplicates"],
                           error="; ".join(res.warnings[:3]) or None)
            self.db.insert("scan_source_runs", {"scan_id": scan_id, "source": sid, "status": "ok" if res.status != "partial" else "partial",
                                                "fetched": stats["fetched"], "new_jobs": stats["new_jobs"], "duplicates": stats["duplicates"],
                                                "filtered_out": stats["filtered_out"], "error": "; ".join(res.warnings[:3]) or None,
                                                "started_at": started, "finished_at": utcnow()})
            log_(f"{stats['fetched']} fetched, {stats['new_jobs']} new, {stats['duplicates']} known, {stats['filtered_out']} filtered")
            self._heartbeat(scan_id)
            self.current["sources"][sid] = "done"

    # ------------------------------------------------------------------ ingestion
    def _ingest_batch(self, scan_id: int, res: FetchResult, prefs: dict, profile: dict) -> dict:
        ing = Ingestor(self.db)
        stats = {"fetched": len(res.jobs), "new_jobs": 0, "duplicates": 0, "filtered_out": 0}
        extra = list(profile.get("skills") or [])
        scorer = Scorer(profile, prefs, self.db.get_setting("scoring_weights") or None)
        npref = notif_prefs(self.db)
        new_ids: list[int] = []
        max_age = prefs.get("posted_within_days")
        cutoff = datetime.now(timezone.utc) - timedelta(days=int(max_age)) if max_age else None
        for raw in res.jobs:
            if self.cancel_event.is_set():
                break
            try:
                nj = normalize(raw, extra_skills=extra)
            except Exception:  # noqa: BLE001
                log.exception("normalisation failed for %s/%s", raw.source, raw.source_job_id)
                continue
            if not nj.title:
                continue
            # Filters only gate NEW records; known jobs are always refreshed (last_seen, status).
            known = self.db.one("SELECT job_id FROM job_sources WHERE source = ? AND source_job_id = ?", (raw.source, raw.source_job_id))
            if not known:
                view = {"title": nj.title, "description": nj.description, "work_mode": nj.work_mode, "employment_type": nj.employment_type,
                        "location_text": nj.location_text, "experience_min": nj.experience_min, "experience_max": nj.experience_max,
                        "salary_min": (nj.salary or {}).get("min"), "salary_max": (nj.salary or {}).get("max"),
                        "visa_sponsorship": nj.visa_sponsorship}
                okf, _why = passes_filters(view, prefs, profile.get("total_experience_years"))
                posted = iso_to_dt(nj.posted_at)
                if okf and cutoff and posted and posted < cutoff:
                    okf = False
                if not okf:
                    stats["filtered_out"] += 1
                    continue
            r = ing.ingest(nj, scan_id)
            if r.outcome in ("new", "reopened_new"):
                stats["new_jobs"] += 1
                new_ids.append(r.job_id)
            else:
                stats["duplicates"] += 1
        # score + quality + contacts for new jobs
        high = []
        for jid in new_ids:
            job = self.db.one("SELECT * FROM jobs WHERE id = ?", (jid,))
            m = scorer.score(job)
            flags = assess(job)
            rep = repeated_listing_flag(self.db, job)
            if rep:
                flags.append(rep)
            ok, why = profile_match(job, prefs, profile.get("total_experience_years"))
            self.db.update("jobs", jid, {"match_score": m["score"], "match_json": dumps(m), "match_method": m["method"],
                                         "match_profile_version": scorer.version, "quality_flags_json": dumps(flags),
                                         "profile_match": 1 if ok else 0, "profile_mismatch": None if ok else why})
            if not ok:
                continue  # stored for history/dedup, but not shown or notified
            for c in contacts_from_text(job.get("description") or "", job.get("apply_url") or "", None):
                cid = save_contact(self.db, company_id=job.get("company_id"), job_id=jid, name=c.get("name"), designation=c.get("designation"),
                                   email=c["email"], phone=None, linkedin_url=None, source_url=c["source_url"] or f"job:{jid}",
                                   source=job["primary_source"], verification="publicly_listed")
                if cid:
                    notify(self.db, "contact_found", f"Recruiter contact found for {job['title']}", c["email"], jid, f"contact:{cid}")
            if job.get("kind") == "post" and job.get("author_url"):
                save_contact(self.db, company_id=job.get("company_id"), job_id=jid, name=job.get("author_name"),
                             designation="Author of hiring post", email=None, phone=None, linkedin_url=job["author_url"],
                             source_url=self.db.scalar("SELECT url FROM job_sources WHERE job_id = ? LIMIT 1", (jid,)) or job["author_url"],
                             source=job["primary_source"], verification="publicly_listed")
            if m["score"] >= npref["high_match_score"]:
                high.append((jid, job, m))
        for jid, job, m in high[:10]:
            notify(self.db, "high_match", f"{m['score']}% match: {job['title']}", f"{job.get('company_name') or 'Unknown company'} · "
                   f"{job.get('location_text') or 'location n/a'}", jid, f"high:{jid}")
        relevant_new = [j for j in new_ids if self.db.scalar("SELECT profile_match FROM jobs WHERE id = ?", (j,)) == 1
                        and (self.db.scalar("SELECT match_score FROM jobs WHERE id = ?", (j,)) or 0) >= npref["min_score_new"]]
        if relevant_new:
            notify(self.db, "new_jobs", f"{len(relevant_new)} new matching job(s) from {res.jobs[0].source if res.jobs else 'scan'}",
                   "Open Discover to review them.", None, f"new:{scan_id}:{res.jobs[0].source if res.jobs else ''}")
        return stats

    def _register_boards(self, boards: list[dict]) -> int:
        added = 0
        now = utcnow()
        include = self.db.get_setting("auto_add_discovered_boards", True)
        for b in boards:
            if b.get("company_id"):
                self.db.update("companies", b["company_id"], {"ats_type": b["ats"], "ats_token": b["token"], "updated_at": now})
                continue
            exists = self.db.one("SELECT id FROM companies WHERE ats_type = ? AND lower(ats_token) = lower(?)", (b["ats"], b["token"]))
            if exists:
                continue
            from ..dedup.normalize import company_key

            name = b.get("name") or b["token"].replace("-", " ").title()
            key = company_key(name) or b["token"].lower()
            row = self.db.one("SELECT id, ats_type FROM companies WHERE company_key = ?", (key,))
            if row:
                if not row["ats_type"]:
                    self.db.update("companies", row["id"], {"ats_type": b["ats"], "ats_token": b["token"],
                                                            "watched": 2 if include else 0, "updated_at": now})
                    added += 1
                continue
            self.db.insert("companies", {"name": name, "company_key": key, "ats_type": b["ats"], "ats_token": b["token"],
                                         "watched": 2 if include else 0, "created_at": now, "updated_at": now})
            added += 1
        return added

    async def _post_enrich(self, scan_id: int, log_lines: list) -> None:
        """Company research for companies of new, relevant jobs (throttled)."""
        limit = int(self.db.get_setting("company_research_per_scan", 8) or 0)
        if not limit:
            return
        rows = self.db.all(
            "SELECT DISTINCT c.id, c.name FROM jobs j JOIN companies c ON c.id = j.company_id "
            "WHERE j.first_scan_id = ? AND c.last_checked_at IS NULL ORDER BY j.match_score DESC LIMIT ?", (scan_id, limit))
        from .company import candidate_website

        for r in rows:
            if self.cancel_event.is_set():
                break
            comp = self.db.one("SELECT * FROM companies WHERE id = ?", (r["id"],))
            if not comp.get("website"):
                job = self.db.one("SELECT * FROM jobs WHERE company_id = ? ORDER BY id DESC LIMIT 1", (r["id"],))
                srcs = self.db.all("SELECT url, apply_url FROM job_sources WHERE job_id = ?", (job["id"],)) if job else []
                hint = candidate_website(job or {}, srcs)
                if hint:
                    from ..dedup.normalize import domain_of

                    self.db.update("companies", r["id"], {"website": hint, "domain": domain_of(hint)})
            try:
                await self.app.researcher.research(r["id"])
            except Exception as e:  # noqa: BLE001
                log_lines.append({"t": utcnow(), "level": "warn", "msg": f"company research failed for {r['name']}: {e}"})

    # ------------------------------------------------------------------ rescoring
    def rescore_all(self, search_profile_id: int | None = None, only_stale: bool = True) -> int:
        profile = self.app.profiles.active() or {}
        sp = search_profiles.get(self.db, search_profile_id)
        prefs = search_profiles.effective_prefs(sp["prefs"], profile)
        scorer = Scorer(profile, prefs, self.db.get_setting("scoring_weights") or None)
        years = profile.get("total_experience_years")
        n = 0
        q = "SELECT * FROM jobs WHERE hidden = 0" + (" AND (match_profile_version IS NULL OR match_profile_version != ?)" if only_stale else "")
        rows = self.db.all(q, (scorer.version,) if only_stale else ())
        for job in rows:
            m = scorer.score(job)
            ok, why = (True, "") if job.get("primary_source") in USER_IMPORTED else profile_match(job, prefs, years)
            self.db.update("jobs", job["id"], {"match_score": m["score"], "match_json": dumps(m), "match_method": m["method"],
                                               "match_profile_version": scorer.version,
                                               "profile_match": 1 if ok else 0, "profile_mismatch": None if ok else why})
            n += 1
        return n


class Scheduler:
    """Runs scheduled scans, status monitoring and follow-up reminders while the app is open."""

    def __init__(self, app):
        self.app = app
        self.db: Database = app.db
        self._task: asyncio.Task | None = None
        self.last_monitor = 0.0
        self.last_tick: str | None = None
        self.monitor_running = False

    @property
    def paused(self) -> bool:
        return bool(self.db.get_setting("paused", False))

    def set_paused(self, paused: bool) -> None:
        self.db.set_setting("paused", bool(paused))
        if paused:
            self.app.http.pause()
        else:
            self.app.http.resume()

    def start(self) -> None:
        if self.paused:
            self.app.http.pause()
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _loop(self) -> None:
        await asyncio.sleep(5)
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("scheduler tick failed")
            await asyncio.sleep(30)

    async def tick(self) -> None:
        self.last_tick = utcnow()
        if self.paused:
            return
        self._follow_ups()
        scanner: Scanner = self.app.scanner
        now = datetime.now(timezone.utc)
        if not scanner.running:
            for sp in search_profiles.list_all(self.db):
                if not sp["enabled"] or not sp["schedule_minutes"]:
                    continue
                last = iso_to_dt(sp.get("last_run_at"))
                if last is None or now - last >= timedelta(minutes=sp["schedule_minutes"]):
                    if not self.app.profiles.active():
                        break  # nothing to search for until a profile exists
                    asyncio.create_task(self._safe_scan(sp["id"]))
                    break
        mon = self.db.get_setting("monitor", {}) or {}
        if mon.get("enabled", True) and not self.monitor_running and time.monotonic() - self.last_monitor > 15 * 60 and not scanner.running:
            self.last_monitor = time.monotonic()
            asyncio.create_task(self._safe_monitor())

    async def _safe_scan(self, sp_id: int) -> None:
        try:
            await self.app.scanner.run(sp_id, "schedule")
        except ScanBusy:
            pass
        except Exception:  # noqa: BLE001
            log.exception("scheduled scan failed")

    async def _safe_monitor(self) -> None:
        from .monitor import run_monitor

        self.monitor_running = True
        try:
            stats = await run_monitor(self.db, self.app.http, limit=int((self.db.get_setting("monitor", {}) or {}).get("batch", 30)))
            log.info("monitor: %s", stats)
        except Exception:  # noqa: BLE001
            log.exception("monitor run failed")
        finally:
            self.monitor_running = False

    def _follow_ups(self) -> None:
        rows = self.db.all("SELECT a.*, j.title, j.company_name FROM applications a JOIN jobs j ON j.id = a.job_id "
                           "WHERE a.follow_up_at IS NOT NULL AND a.follow_up_at <= ? AND a.follow_up_notified_at IS NULL", (utcnow(),))
        for r in rows:
            notify(self.db, "follow_up", f"Follow up: {r['title']}", f"{r.get('company_name') or ''} — reminder you set", r["job_id"],
                   f"follow:{r['id']}:{r['follow_up_at']}")
            self.db.update("applications", r["id"], {"follow_up_notified_at": utcnow()})
