"""Local HTTP API consumed by the desktop UI (bound to 127.0.0.1, token-protected)."""
from __future__ import annotations

import asyncio
import hmac
import logging
import os
import subprocess
import sys
import webbrowser
from contextlib import asynccontextmanager
from importlib import resources
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from platformdirs import user_downloads_dir

from .. import APP_NAME, __version__
from ..ai.hardware import hardware_summary
from ..ai.provider import AIUnavailable, is_local_url
from ..ai.tasks import analyze_job
from ..config import IS_ANDROID, MAX_RESUME_BYTES
from ..connectors.base import FetchContext
from ..connectors.imports import ImportNeedsText, import_email_file, import_text, import_url
from ..connectors.search import detect_ats
from ..core import App
from ..db import dumps, loads, utcnow
from ..dedup.engine import Ingestor, job_sources_for, merge_jobs, split_source
from ..dedup.normalize import company_key, domain_of
from ..matching.scorer import Scorer, profile_match, target_roles
from ..nlp.extract import split_sections
from ..nlp.taxonomy import ROLES, all_skills
from ..pipeline.normalize import normalize
from ..resume.extract import ResumeFileError
from ..services import backup as backup_svc
from ..services import notifications as notif
from ..services import search_profiles
from ..services.monitor import apply_check, check_job, history, run_monitor
from ..services.job_filters import experience_clause, location_clause
from ..services.quality import assess
from ..services.scanner import ScanBusy
from ..services.sources import credentials_for, set_config, source_view
from ..util.http import FetchError

log = logging.getLogger(__name__)

APP_STATUSES = ["new", "interested", "saved", "applied", "assessment", "interview", "offer", "rejected", "selected", "not_interested", "expired"]
JOB_STATUSES = ["active", "closed", "expired", "unavailable", "unknown", "requires_verification"]


def create_app(app_ctx_factory, token: str, allowed_hosts: set[str] | None = None) -> FastAPI:
    state: dict[str, Any] = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        ctx: App = app_ctx_factory()
        state["app"] = ctx
        await ctx.start()
        yield
        await ctx.shutdown()

    api = FastAPI(title=APP_NAME, version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    def A() -> App:
        return state["app"]

    @api.middleware("http")
    async def security(request: Request, call_next):
        host = (request.headers.get("host") or "").split(":")[0]
        if allowed_hosts and host not in allowed_hosts:
            return JSONResponse({"detail": "forbidden host"}, status_code=403)
        if request.url.path.startswith("/api/"):
            sent = request.headers.get("x-agent-token") or request.query_params.get("token") or ""
            if not hmac.compare_digest(sent, token):
                return JSONResponse({"detail": "unauthorized"}, status_code=401)
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' https: data:; style-src 'self' 'unsafe-inline'; "
                                                   "script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
        return resp

    @api.exception_handler(ResumeFileError)
    async def _resume_err(_, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    # ------------------------------------------------------------------ meta
    @api.get("/api/health")
    async def health():
        return {"ok": True, "version": __version__}

    @api.get("/api/bootstrap")
    async def bootstrap():
        a = A()
        prof = a.profiles.active()
        return {"version": __version__, "app_name": APP_NAME, "has_profile": bool(prof), "paused": a.scheduler.paused,
                "scanning": a.scanner.running, "data_dir": str(a.paths.root), "secret_backend": a.secrets.backend,
                "ai_enabled": a.ai().enabled, "jobs": a.db.scalar("SELECT COUNT(*) FROM jobs WHERE hidden = 0"),
                "platform": "android" if IS_ANDROID else sys.platform,
                "basics_missing": search_profiles.basics_missing(prof, search_profiles.get(a.db)["prefs"]) if prof else ["resume or profile"]}

    @api.get("/api/dashboard")
    async def dashboard():
        db = A().db
        c = lambda sql, p=(): db.scalar(sql, p) or 0  # noqa: E731
        settings_high = notif.prefs(db)["high_match_score"]
        stats = {
            "total_jobs": c("SELECT COUNT(*) FROM jobs WHERE hidden = 0"),
            "new_jobs": c("SELECT COUNT(*) FROM jobs WHERE hidden = 0 AND seen_by_user_at IS NULL"),
            "active_jobs": c("SELECT COUNT(*) FROM jobs WHERE hidden = 0 AND status = 'active'"),
            "high_match": c("SELECT COUNT(*) FROM jobs WHERE hidden = 0 AND match_score >= ? AND status NOT IN ('closed','expired','unavailable')", (settings_high,)),
            "saved": c("SELECT COUNT(*) FROM applications WHERE status IN ('saved','interested')"),
            "applications": c("SELECT COUNT(*) FROM applications WHERE status NOT IN ('saved','interested','new','not_interested')"),
            "interviews": c("SELECT COUNT(*) FROM applications WHERE status IN ('assessment','interview')"),
            "offers": c("SELECT COUNT(*) FROM applications WHERE status IN ('offer','selected')"),
            "avg_match": round(db.scalar("SELECT AVG(match_score) FROM jobs WHERE hidden = 0 AND match_score IS NOT NULL") or 0, 1),
            "companies": c("SELECT COUNT(*) FROM companies"),
            "contacts": c("SELECT COUNT(*) FROM contacts"),
            "high_match_threshold": settings_high,
        }
        pipeline = db.all("SELECT status, COUNT(*) AS n FROM applications GROUP BY status")
        recent = [_job_card(r) for r in db.all(_JOB_SELECT + " WHERE j.hidden = 0 ORDER BY j.first_seen_at DESC, j.match_score DESC LIMIT 8")]
        scans = db.all("SELECT * FROM scan_runs ORDER BY id DESC LIMIT 5")
        for s in scans:
            s.pop("log_json", None)
        status_changes = db.all("SELECT h.*, j.title, j.company_name FROM job_status_history h JOIN jobs j ON j.id = h.job_id "
                                "WHERE h.previous_status IS NOT NULL AND h.previous_status != h.status ORDER BY h.id DESC LIMIT 8")
        app_events = db.all("SELECT e.*, j.title, j.company_name FROM application_events e JOIN applications a ON a.id = e.application_id "
                            "JOIN jobs j ON j.id = a.job_id ORDER BY e.id DESC LIMIT 8")
        a = A()
        srcs = [source_view(db, conn, a.secrets) for conn in a.connectors.values() if conn.info.implemented and conn.info.scan_mode == "scan"]
        health = {}
        for s in srcs:
            health[s["status"]] = health.get(s["status"], 0) + 1
        by_source = db.all("SELECT source, COUNT(DISTINCT job_id) AS n FROM job_sources GROUP BY source ORDER BY n DESC LIMIT 12")
        return {"stats": stats, "pipeline": pipeline, "recent_jobs": recent, "scans": scans, "status_changes": status_changes,
                "application_events": app_events, "source_health": health, "jobs_by_source": by_source,
                "scan": _scan_state(a), "paused": a.scheduler.paused, "has_profile": bool(a.profiles.active())}

    @api.get("/api/taxonomy")
    async def taxonomy():
        return {"skills": sorted(all_skills().keys()), "roles": [r["title"] for r in ROLES], "app_statuses": APP_STATUSES,
                "job_statuses": JOB_STATUSES}

    # ------------------------------------------------------------------ profile / resume
    @api.post("/api/resumes")
    async def upload_resume(file: UploadFile = File(...), label: str | None = Form(None)):
        data = await file.read(MAX_RESUME_BYTES + 1)
        a = A()
        res = await a.profiles.add_resume(data, file.filename or "resume", label, a.ai())
        if res.get("activated"):
            asyncio.create_task(_rescore(a))
        return res

    @api.get("/api/resumes")
    async def list_resumes():
        return A().db.all("SELECT id, label, filename, mime, parse_method, is_active, created_at FROM resumes ORDER BY id DESC")

    @api.delete("/api/resumes/{rid}")
    async def delete_resume(rid: int, delete_profiles: bool = False):
        A().profiles.delete_resume(rid, delete_profiles)
        return {"ok": True}

    @api.post("/api/resumes/{rid}/reanalyze")
    async def reanalyze(rid: int):
        a = A()
        row = a.db.one("SELECT * FROM resumes WHERE id = ?", (rid,))
        if not row:
            raise HTTPException(404, "resume not found")
        from ..ai.tasks import enrich_profile
        from ..resume.parser import parse_resume
        from ..services.profile import profile_from_parsed

        parsed = parse_resume(row["text"])
        note = None
        ai = a.ai()
        if ai.enabled:
            try:
                parsed = await enrich_profile(ai, row["text"], parsed)
            except AIUnavailable as e:
                note = str(e)
        else:
            note = "No AI model configured; algorithmic analysis used."
        a.db.update("resumes", rid, {"parsed_json": dumps(parsed), "parse_method": parsed.get("method")})
        return {"suggested": profile_from_parsed(parsed), "note": note, "method": parsed.get("method")}

    @api.get("/api/profile")
    async def get_active_profile():
        return {"profile": A().profiles.active()}

    @api.get("/api/profiles")
    async def list_profiles():
        return A().profiles.list()

    @api.post("/api/profiles")
    async def new_profile():
        return A().profiles.get(A().profiles.create_blank())

    @api.get("/api/profiles/{pid}")
    async def get_profile(pid: int):
        p = A().profiles.get(pid)
        if not p:
            raise HTTPException(404, "profile not found")
        return p

    @api.put("/api/profiles/{pid}")
    async def update_profile(pid: int, data: dict = Body(...)):
        a = A()
        try:
            p = a.profiles.update(pid, data)
        except KeyError:
            raise HTTPException(404, "profile not found") from None
        if p.get("_active"):
            asyncio.create_task(_rescore(a))
        return p

    @api.post("/api/profiles/{pid}/activate")
    async def activate_profile(pid: int):
        a = A()
        try:
            a.profiles.activate(pid)
        except KeyError:
            raise HTTPException(404, "profile not found") from None
        asyncio.create_task(_rescore(a))
        return {"ok": True}

    @api.delete("/api/profiles/{pid}")
    async def delete_profile(pid: int):
        A().profiles.delete_profile(pid)
        return {"ok": True}

    # ------------------------------------------------------------------ search profiles
    @api.get("/api/search-profiles")
    async def sp_list():
        return search_profiles.list_all(A().db)

    @api.post("/api/search-profiles")
    async def sp_create(data: dict = Body(...)):
        return search_profiles.save(A().db, data)

    @api.put("/api/search-profiles/{sid}")
    async def sp_update(sid: int, data: dict = Body(...)):
        a = A()
        res = search_profiles.save(a.db, data, sid)
        if res.get("is_default"):
            asyncio.create_task(_rescore(a))
        return res

    @api.delete("/api/search-profiles/{sid}")
    async def sp_delete(sid: int):
        search_profiles.delete(A().db, sid)
        return {"ok": True}

    # ------------------------------------------------------------------ jobs
    @api.get("/api/jobs")
    async def jobs(view: str = "discover", q: str | None = None, status: str | None = None, source: str | None = None,
                   min_score: float | None = None, work_mode: str | None = None, kind: str | None = None, company_id: int | None = None,
                   employment_type: str | None = None, new_only: bool = False, include_closed: bool = False, sort: str = "newest",
                   location: str | None = None, experience: str | None = None, include_unknown_exp: bool = True,
                   profile_only: bool = False,
                   page: int = Query(1, ge=1), page_size: int = Query(30, ge=1, le=200)):
        db = A().db
        where = ["j.hidden = 0"]
        params: list = []
        if profile_only or view == "recommended":
            where.append("j.profile_match = 1")  # your job titles, region, experience range and exclusions
        if view == "recommended":
            thr = min_score if min_score is not None else 60
            where.append("j.match_score >= ?")
            params.append(thr)
            where.append("j.status NOT IN ('closed','expired','unavailable')")
            where.append("(a.status IS NULL OR a.status NOT IN ('not_interested','rejected'))")
            if sort == "newest":
                sort = "score"
        elif view == "saved":
            where.append("a.status IN ('saved','interested')")
        elif view == "discover" and not include_closed and not status:
            where.append("j.status NOT IN ('closed','expired','unavailable')")
            where.append("(a.status IS NULL OR a.status != 'not_interested')")
        if q:
            like = f"%{q}%"
            text_cond = "j.title LIKE ? OR j.company_name LIKE ? OR j.location_text LIKE ? OR j.description LIKE ?"
            loc_sql, loc_params = location_clause(q) if len(q.strip()) >= 3 else ("", [])
            where.append(f"({text_cond}{' OR ' + loc_sql if loc_sql else ''})")
            params += [like, like, like, like, *loc_params]
        if status:
            where.append("j.status = ?")
            params.append(status)
        if source:
            where.append("EXISTS (SELECT 1 FROM job_sources s WHERE s.job_id = j.id AND s.source = ?)")
            params.append(source)
        if min_score is not None and view != "recommended":
            where.append("j.match_score >= ?")
            params.append(min_score)
        if work_mode:
            where.append("j.work_mode = ?")
            params.append(work_mode)
        if kind:
            where.append("j.kind = ?")
            params.append(kind)
        if company_id:
            where.append("j.company_id = ?")
            params.append(company_id)
        if employment_type:
            where.append("j.employment_type = ?")
            params.append(employment_type)
        if new_only:
            where.append("j.seen_by_user_at IS NULL")
        if location:
            sql_loc, p_loc = location_clause(location)
            if sql_loc:
                where.append(sql_loc)
                params += p_loc
        my_years = (A().profiles.active() or {}).get("total_experience_years")
        if experience:
            sql_exp, p_exp = experience_clause(experience, my_years, include_unknown_exp)
            if sql_exp:
                where.append(sql_exp)
                params += p_exp
        order = {"score": "COALESCE(j.match_score, -1) DESC, j.first_seen_at DESC", "newest": "j.first_seen_at DESC, j.id DESC",
                 "posted": "COALESCE(j.posted_at, j.first_seen_at) DESC", "company": "j.company_name COLLATE NOCASE ASC"}.get(sort, "j.first_seen_at DESC")
        w = " WHERE " + " AND ".join(where)
        total = db.scalar("SELECT COUNT(*) FROM jobs j LEFT JOIN applications a ON a.job_id = j.id" + w, tuple(params))
        rows = db.all(_JOB_SELECT + w + f" ORDER BY {order} LIMIT ? OFFSET ?", (*params, page_size, (page - 1) * page_size))
        return {"total": total, "page": page, "page_size": page_size, "items": [_job_card(r) for r in rows],
                "my_experience_years": my_years}

    @api.get("/api/jobs/{jid}")
    async def job_detail(jid: int):
        db = A().db
        j = db.one("SELECT * FROM jobs WHERE id = ?", (jid,))
        if not j:
            raise HTTPException(404, "job not found")
        j["match"] = loads(j.pop("match_json"), None)
        j["ai_analysis"] = loads(j.pop("ai_analysis_json"), None)
        j["quality_flags"] = loads(j.pop("quality_flags_json"), [])
        j["skills"] = loads(j.pop("skills_json"), {})
        j["sections"] = split_sections(j.get("description") or "")
        j.pop("description_html", None)
        srcs = job_sources_for(db, jid)
        for s in srcs:
            conn = A().connectors.get(s["source"])
            s["source_name"] = conn.info.name if conn else _source_label(s["source"])
            s["attribution"] = conn.info.attribution if conn else ""
        j["sources"] = srcs
        j["status_history"] = history(db, jid)
        j["company"] = db.one("SELECT * FROM companies WHERE id = ?", (j["company_id"],)) if j.get("company_id") else None
        if j["company"]:
            j["company"]["facts"] = loads(j["company"].pop("facts_json"), [])
            j["company"]["locations"] = loads(j["company"].pop("locations_json"), [])
        j["contacts"] = db.all("SELECT * FROM contacts WHERE job_id = ? OR (company_id IS NOT NULL AND company_id = ?) "
                               "ORDER BY CASE verification WHEN 'verified' THEN 0 WHEN 'publicly_listed' THEN 1 ELSE 2 END, id",
                               (jid, j.get("company_id") or -1))
        app = db.one("SELECT * FROM applications WHERE job_id = ?", (jid,))
        if app:
            app["events"] = db.all("SELECT * FROM application_events WHERE application_id = ? ORDER BY id DESC", (app["id"],))
        j["application"] = app
        j["previous_job"] = db.one("SELECT id, title, status, first_seen_at FROM jobs WHERE id = ?", (j["previous_job_id"],)) if j.get("previous_job_id") else None
        j["is_new"] = j.get("seen_by_user_at") is None
        return j

    @api.post("/api/jobs/{jid}/seen")
    async def job_seen(jid: int):
        A().db.execute("UPDATE jobs SET seen_by_user_at = COALESCE(seen_by_user_at, ?) WHERE id = ?", (utcnow(), jid))
        return {"ok": True}

    @api.post("/api/jobs/seen-all")
    async def jobs_seen_all():
        n = A().db.execute("UPDATE jobs SET seen_by_user_at = ? WHERE seen_by_user_at IS NULL", (utcnow(),)).rowcount
        return {"updated": n}

    @api.post("/api/jobs/{jid}/hide")
    async def job_hide(jid: int, hidden: bool = True):
        A().db.update("jobs", jid, {"hidden": 1 if hidden else 0})
        return {"ok": True}

    @api.post("/api/jobs/{jid}/check")
    async def job_check(jid: int):
        a = A()
        job = a.db.one("SELECT * FROM jobs WHERE id = ?", (jid,))
        if not job:
            raise HTTPException(404, "job not found")
        chk = await check_job(a.http, job, a.db.all("SELECT * FROM job_sources WHERE job_id = ?", (jid,)))
        changed = apply_check(a.db, job, chk)
        return {"changed": changed, "result": chk.result, "status": chk.status or job["status"], "reason": chk.reason, "confidence": chk.confidence}

    @api.put("/api/jobs/{jid}/status")
    async def job_set_status(jid: int, data: dict = Body(...)):
        st = data.get("status")
        if st not in JOB_STATUSES:
            raise HTTPException(400, "invalid status")
        db = A().db
        job = db.one("SELECT * FROM jobs WHERE id = ?", (jid,))
        if not job:
            raise HTTPException(404, "job not found")
        from ..services.monitor import Check

        apply_check(db, job, Check(st, "user", f"Set manually: {data.get('reason') or 'verified by you'}", 1.0, None, pending_404=0))
        return {"ok": True}

    @api.post("/api/jobs/{jid}/ai-analysis")
    async def job_ai(jid: int):
        a = A()
        ai = a.ai()
        if not ai.enabled:
            raise HTTPException(400, "No AI model is configured. The algorithmic match analysis is shown instead; configure a local model in Settings → AI.")
        job = a.db.one("SELECT * FROM jobs WHERE id = ?", (jid,))
        if not job:
            raise HTTPException(404, "job not found")
        profile = a.profiles.active() or {}
        match = loads(job.get("match_json"), {}) or {}
        try:
            res = await analyze_job(ai, profile, job, match)
        except AIUnavailable as e:
            raise HTTPException(503, f"AI unavailable: {e}") from e
        a.db.update("jobs", jid, {"ai_analysis_json": dumps(res)})
        return res

    @api.post("/api/jobs/{jid}/rescore")
    async def job_rescore(jid: int):
        a = A()
        job = a.db.one("SELECT * FROM jobs WHERE id = ?", (jid,))
        if not job:
            raise HTTPException(404, "job not found")
        prof = a.profiles.active() or {}
        eff = search_profiles.effective_prefs(search_profiles.get(a.db)["prefs"], prof)
        sc = Scorer(prof, eff, a.db.get_setting("scoring_weights") or None)
        sem = None
        ai = a.ai()
        if ai.enabled and ai.cfg.embed_model:
            try:
                from ..ai.tasks import embedding_similarity
                from ..matching.scorer import _profile_text

                sims = await embedding_similarity(ai, a.db, _profile_text(sc.profile), sc.version, [job])
                sem = sims.get(jid)
            except AIUnavailable:
                sem = None
        m = sc.score(job, semantic_override=sem)
        if sem is not None:
            m["method"] = "algorithmic + local embeddings"
        ok, why = profile_match(job, eff, prof.get("total_experience_years"))
        a.db.update("jobs", jid, {"match_score": m["score"], "match_json": dumps(m), "match_method": m["method"], "match_profile_version": sc.version,
                                  "quality_flags_json": dumps(assess(job)), "profile_match": 1 if ok else 0, "profile_mismatch": None if ok else why})
        return m

    @api.post("/api/jobs/merge")
    async def jobs_merge(data: dict = Body(...)):
        merge_jobs(A().db, int(data["keep_id"]), int(data["drop_id"]))
        return {"ok": True}

    @api.post("/api/job-sources/{sid}/split")
    async def source_split(sid: int):
        try:
            return {"job_id": split_source(A().db, sid)}
        except ValueError as e:
            raise HTTPException(404, str(e)) from e

    # ------------------------------------------------------------------ applications
    @api.get("/api/applications")
    async def applications(status: str | None = None):
        db = A().db
        sql = ("SELECT a.*, j.title, j.company_name, j.company_id, j.location_text, j.status AS job_status, j.match_score, j.apply_url, j.work_mode "
               "FROM applications a JOIN jobs j ON j.id = a.job_id")
        params: tuple = ()
        if status:
            sql += " WHERE a.status = ?"
            params = (status,)
        return db.all(sql + " ORDER BY a.updated_at DESC", params)

    @api.post("/api/applications")
    async def app_create(data: dict = Body(...)):
        db = A().db
        jid = int(data["job_id"])
        st = data.get("status") or "saved"
        if st not in APP_STATUSES:
            raise HTTPException(400, "invalid status")
        if not db.one("SELECT id FROM jobs WHERE id = ?", (jid,)):
            raise HTTPException(404, "job not found")
        now = utcnow()
        with db.transaction():
            existing = db.one("SELECT * FROM applications WHERE job_id = ?", (jid,))
            if existing:
                return await _app_update(existing["id"], {"status": st})
            job = db.one("SELECT apply_url FROM jobs WHERE id = ?", (jid,))
            aid = db.insert("applications", {"job_id": jid, "status": st, "notes": "", "application_url": job["apply_url"],
                                             "applied_at": now if st == "applied" else None, "created_at": now, "updated_at": now})
            db.insert("application_events", {"application_id": aid, "from_status": None, "to_status": st, "note": "created", "at": now})
            db.execute("UPDATE jobs SET seen_by_user_at = COALESCE(seen_by_user_at, ?) WHERE id = ?", (now, jid))
        return db.one("SELECT * FROM applications WHERE id = ?", (aid,))

    async def _app_update(aid: int, data: dict):
        db = A().db
        cur = db.one("SELECT * FROM applications WHERE id = ?", (aid,))
        if not cur:
            raise HTTPException(404, "application not found")
        allowed = {"status", "notes", "applied_at", "interview_at", "follow_up_at", "recruiter_name", "recruiter_email", "recruiter_url", "application_url"}
        upd = {k: v for k, v in data.items() if k in allowed}
        if "status" in upd and upd["status"] not in APP_STATUSES:
            raise HTTPException(400, "invalid status")
        for k in ("applied_at", "interview_at", "follow_up_at"):
            if k in upd and upd[k] == "":
                upd[k] = None
        if "follow_up_at" in upd:
            upd["follow_up_notified_at"] = None
        now = utcnow()
        if upd.get("status") == "applied" and not cur.get("applied_at") and "applied_at" not in upd:
            upd["applied_at"] = now
        upd["updated_at"] = now
        db.update("applications", aid, upd)
        if "status" in upd and upd["status"] != cur["status"]:
            db.insert("application_events", {"application_id": aid, "from_status": cur["status"], "to_status": upd["status"],
                                             "note": data.get("event_note"), "at": now})
        elif data.get("event_note"):
            db.insert("application_events", {"application_id": aid, "from_status": cur["status"], "to_status": cur["status"],
                                             "note": data["event_note"], "at": now})
        return db.one("SELECT * FROM applications WHERE id = ?", (aid,))

    @api.put("/api/applications/{aid}")
    async def app_update(aid: int, data: dict = Body(...)):
        return await _app_update(aid, data)

    @api.delete("/api/applications/{aid}")
    async def app_delete(aid: int):
        A().db.execute("DELETE FROM applications WHERE id = ?", (aid,))
        return {"ok": True}

    # ------------------------------------------------------------------ companies & contacts
    @api.get("/api/companies")
    async def companies(q: str | None = None, watched: bool | None = None):
        db = A().db
        sql = ("SELECT c.id, c.name, c.website, c.domain, c.industry, c.size, c.headquarters, c.logo_url, c.ats_type, c.ats_token, c.watched, "
               "c.careers_url, c.research_status, c.last_checked_at, "
               "(SELECT COUNT(*) FROM jobs j WHERE j.company_id = c.id AND j.hidden = 0) AS job_count, "
               "(SELECT COUNT(*) FROM jobs j WHERE j.company_id = c.id AND j.hidden = 0 AND j.status = 'active') AS active_jobs, "
               "(SELECT MAX(match_score) FROM jobs j WHERE j.company_id = c.id) AS best_match, "
               "(SELECT COUNT(*) FROM contacts k WHERE k.company_id = c.id) AS contact_count FROM companies c")
        where, params = [], []
        if q:
            where.append("c.name LIKE ?")
            params.append(f"%{q}%")
        if watched is not None:
            where.append("c.watched >= 1" if watched else "c.watched = 0")
        if where:
            sql += " WHERE " + " AND ".join(where)
        return db.all(sql + " ORDER BY job_count DESC, c.name COLLATE NOCASE LIMIT 500", tuple(params))

    @api.get("/api/companies/{cid}")
    async def company(cid: int):
        db = A().db
        c = db.one("SELECT * FROM companies WHERE id = ?", (cid,))
        if not c:
            raise HTTPException(404, "company not found")
        c["facts"] = loads(c.pop("facts_json"), [])
        c["locations"] = loads(c.pop("locations_json"), [])
        c["jobs"] = [_job_card(r) for r in db.all(_JOB_SELECT + " WHERE j.company_id = ? ORDER BY j.first_seen_at DESC", (cid,))]
        c["contacts"] = db.all("SELECT * FROM contacts WHERE company_id = ? ORDER BY verification DESC, id", (cid,))
        return c

    @api.post("/api/companies/{cid}/research")
    async def company_research(cid: int):
        try:
            res = await A().researcher.research(cid, force=True)
        except ValueError as e:
            raise HTTPException(404, str(e)) from e
        return {"ok": True, "notes": res.get("research_notes", [])}

    @api.post("/api/companies")
    async def company_watch(data: dict = Body(...)):
        """Watch a company by name + website/careers URL (ATS auto-detected)."""
        db = A().db
        name = (data.get("name") or "").strip()
        careers = (data.get("careers_url") or "").strip() or None
        website = (data.get("website") or "").strip() or None
        for u in (careers, website):
            if u and not u.startswith(("http://", "https://")):
                raise HTTPException(400, "URLs must start with http:// or https://")
        det = detect_ats(careers or "") or detect_ats(website or "")
        if data.get("ats_type") and data.get("ats_token"):
            det = (data["ats_type"], data["ats_token"])
        if not name and det:
            name = det[1].replace("-", " ").title()
        if not name:
            raise HTTPException(400, "Company name is required")
        key = company_key(name)
        now = utcnow()
        row = db.one("SELECT id FROM companies WHERE company_key = ?", (key,))
        vals = {"watched": 1, "updated_at": now}
        if careers:
            vals["careers_url"] = careers
        if website:
            vals.update(website=website, domain=domain_of(website))
        if det:
            vals.update(ats_type=det[0], ats_token=det[1])
        if row:
            db.update("companies", row["id"], vals)
            cid = row["id"]
        else:
            cid = db.insert("companies", {"name": name, "company_key": key, "created_at": now, **vals})
        return {"id": cid, "ats": det, "message": (f"Detected {det[0]} board '{det[1]}' — it will be scanned through the official API."
                                                   if det else "No supported ATS detected; the careers page will be read for structured job data.")}

    @api.put("/api/companies/{cid}")
    async def company_update(cid: int, data: dict = Body(...)):
        allowed = {"watched", "careers_url", "website", "ats_type", "ats_token", "name"}
        upd = {k: v for k, v in data.items() if k in allowed}
        if "website" in upd:
            upd["domain"] = domain_of(upd["website"])
        upd["updated_at"] = utcnow()
        A().db.update("companies", cid, upd)
        return {"ok": True}

    @api.get("/api/contacts")
    async def contacts(company_id: int | None = None, verification: str | None = None):
        sql = "SELECT k.*, c.name AS company_name, j.title AS job_title FROM contacts k LEFT JOIN companies c ON c.id = k.company_id LEFT JOIN jobs j ON j.id = k.job_id"
        where, params = [], []
        if company_id:
            where.append("k.company_id = ?")
            params.append(company_id)
        if verification:
            where.append("k.verification = ?")
            params.append(verification)
        if where:
            sql += " WHERE " + " AND ".join(where)
        return A().db.all(sql + " ORDER BY CASE k.verification WHEN 'verified' THEN 0 WHEN 'publicly_listed' THEN 1 ELSE 2 END, k.id DESC LIMIT 1000", tuple(params))

    @api.delete("/api/contacts/{kid}")
    async def contact_delete(kid: int):
        A().db.execute("DELETE FROM contacts WHERE id = ?", (kid,))
        return {"ok": True}

    # ------------------------------------------------------------------ scans
    @api.post("/api/scans")
    async def start_scan(data: dict = Body(default={})):
        a = A()
        if a.scanner.running:
            raise HTTPException(409, "A scan is already running")
        if a.scheduler.paused:
            raise HTTPException(409, "Background operations are paused. Resume them to scan.")
        prof = a.profiles.active()
        missing = search_profiles.basics_missing(prof, search_profiles.get(a.db, data.get("search_profile_id"))["prefs"]) if prof else ["a resume or profile"]
        if missing:
            raise HTTPException(400, f"Before scanning, add your {', '.join(missing)} in Resume & profile → Job search basics.")

        async def go():
            try:
                await a.scanner.run(data.get("search_profile_id"), "manual", data.get("sources"))
            except ScanBusy:
                pass
            except Exception:  # noqa: BLE001
                log.exception("manual scan failed")

        asyncio.create_task(go())
        await asyncio.sleep(0.2)
        return _scan_state(a)

    @api.get("/api/scans/current")
    async def scan_current():
        return _scan_state(A())

    @api.post("/api/scans/cancel")
    async def scan_cancel():
        A().scanner.cancel()
        return {"ok": True}

    @api.get("/api/scans")
    async def scans(limit: int = 30):
        rows = A().db.all("SELECT s.*, p.name AS search_profile FROM scan_runs s LEFT JOIN search_profiles p ON p.id = s.search_profile_id "
                          "ORDER BY s.id DESC LIMIT ?", (limit,))
        for r in rows:
            r.pop("log_json", None)
        return rows

    @api.get("/api/scans/{sid}")
    async def scan_detail(sid: int):
        db = A().db
        s = db.one("SELECT * FROM scan_runs WHERE id = ?", (sid,))
        if not s:
            raise HTTPException(404, "scan not found")
        s["log"] = loads(s.pop("log_json"), [])
        s["sources"] = db.all("SELECT * FROM scan_source_runs WHERE scan_id = ? ORDER BY id", (sid,))
        return s

    @api.post("/api/monitor/run")
    async def monitor_run(data: dict = Body(default={})):
        a = A()
        return await run_monitor(a.db, a.http, limit=int(data.get("limit", 25)), only_ids=data.get("job_ids"))

    @api.post("/api/pause")
    async def pause(data: dict = Body(...)):
        a = A()
        a.scheduler.set_paused(bool(data.get("paused")))
        if data.get("paused"):
            a.scanner.cancel()
        return {"paused": a.scheduler.paused}

    # ------------------------------------------------------------------ sources
    @api.get("/api/sources")
    async def sources():
        a = A()
        return [source_view(a.db, c, a.secrets) for c in a.connectors.values()]

    @api.put("/api/sources/{sid}")
    async def source_update(sid: str, data: dict = Body(...)):
        a = A()
        conn = a.connectors.get(sid)
        if not conn:
            raise HTTPException(404, "unknown source")
        if "enabled" in data:
            if data["enabled"] and (not conn.info.implemented or conn.info.scan_mode != "scan"):
                raise HTTPException(400, "This source cannot be enabled for automatic scanning")
            a.db.update("sources", sid, {"enabled": 1 if data["enabled"] else 0,
                                         "status": "untested" if data["enabled"] else "disabled"})
        if "config" in data and isinstance(data["config"], dict):
            cfg = data["config"]
            if sid == "web_search" and cfg.get("searxng_url") and not str(cfg["searxng_url"]).startswith(("http://", "https://")):
                raise HTTPException(400, "SearXNG URL must start with http:// or https://")
            set_config(a.db, sid, cfg)
        return source_view(a.db, conn, a.secrets)

    @api.put("/api/sources/{sid}/credentials")
    async def source_creds(sid: str, data: dict = Body(...)):
        a = A()
        conn = a.connectors.get(sid)
        if not conn:
            raise HTTPException(404, "unknown source")
        keys = {c["key"] for c in conn.info.credentials}
        for k, v in data.items():
            if k in keys:
                a.secrets.set(f"{sid}:{k}", (v or "").strip() or None)
        return source_view(a.db, conn, a.secrets)

    @api.post("/api/sources/{sid}/test")
    async def source_test(sid: str):
        a = A()
        conn = a.connectors.get(sid)
        if not conn or not conn.info.implemented or conn.info.scan_mode != "scan":
            raise HTTPException(400, "This source cannot be tested")
        prof = a.profiles.active() or {}
        sp = search_profiles.get(a.db)
        sp["prefs"] = search_profiles.effective_prefs(sp["prefs"], prof)
        roles = sp["prefs"]["roles"]
        if not roles:
            return {"ok": False, "status": "needs_config", "message": "Add your job titles in Resume & profile first — sources are searched for those titles."}
        row = a.db.one("SELECT config_json FROM sources WHERE id = ?", (sid,))
        watched = a.db.all("SELECT id, name, ats_type, ats_token, careers_url FROM companies WHERE watched >= 1")
        ctx = FetchContext(http=a.http, roles=roles, prefs=sp["prefs"], config=loads(row["config_json"], {}) if row else {},
                           credentials=credentials_for(a.secrets, conn), limit=20, watched_companies=watched)
        need = conn.needs_config(ctx)
        if need:
            a.db.update("sources", sid, {"status": "needs_config", "last_error": need})
            return {"ok": False, "status": "needs_config", "message": need}
        try:
            res = await asyncio.wait_for(conn.test(ctx), timeout=180)
        except (FetchError, asyncio.TimeoutError) as e:
            msg = str(e) or "timed out"
            a.db.update("sources", sid, {"status": "failing", "last_error": msg, "last_attempt_at": utcnow()})
            return {"ok": False, "status": "failing", "message": msg}
        except Exception as e:  # noqa: BLE001
            log.exception("source test crashed")
            return {"ok": False, "status": "failing", "message": f"{e.__class__.__name__}: {e}"}
        ok = res.status != "failed"
        a.db.update("sources", sid, {"status": ("working" if res.status == "ok" else "degraded") if ok else "failing",
                                     "last_error": res.error or ("; ".join(res.warnings[:2]) or None), "last_attempt_at": utcnow()})
        return {"ok": ok, "status": res.status, "message": res.error or (f"Reachable — {len(res.jobs)} relevant job(s) in a quick sample"
                                                                          f" for roles: {', '.join(roles[:3])}"),
                "sample": [{"title": j.title, "company": j.company, "location": j.location, "url": j.url} for j in res.jobs[:8]],
                "warnings": res.warnings[:5], "discovered_boards": res.discovered_boards[:10]}

    # ------------------------------------------------------------------ imports
    @api.post("/api/import/url")
    async def imp_url(data: dict = Body(...)):
        a = A()
        try:
            raws = await import_url(a.http, data.get("url") or "", data.get("title"), data.get("company"), data.get("text"))
        except ImportNeedsText as e:
            return JSONResponse({"needs_text": True, "detail": str(e)}, status_code=422)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return await _ingest_imports(a, raws)

    @api.post("/api/import/text")
    async def imp_text(data: dict = Body(...)):
        a = A()
        text = (data.get("text") or "").strip()
        if len(text) < 20 and not data.get("title"):
            raise HTTPException(400, "Paste the job or post text (at least a few lines).")
        sp = search_profiles.get(a.db)
        raw = import_text(text, url=(data.get("url") or None), title=data.get("title"), company=data.get("company"),
                          roles=target_roles(a.profiles.active() or {}, sp["prefs"]))
        return await _ingest_imports(a, [raw])

    @api.post("/api/import/email")
    async def imp_email(file: UploadFile = File(...)):
        a = A()
        data = await file.read(60 * 1024 * 1024 + 1)
        if len(data) > 60 * 1024 * 1024:
            raise HTTPException(400, "File too large (max 60 MB)")
        raws = await asyncio.to_thread(import_email_file, data, file.filename or "mail.eml")
        if not raws:
            return {"imported": 0, "new": 0, "duplicates": 0, "jobs": [], "message": "No job links from supported portals were found in this file."}
        return await _ingest_imports(a, raws)

    # ------------------------------------------------------------------ notifications
    @api.get("/api/notifications")
    async def notifications(unread: bool = False, limit: int = 100):
        db = A().db
        sql = "SELECT * FROM notifications" + (" WHERE read_at IS NULL" if unread else "") + " ORDER BY id DESC LIMIT ?"
        return {"items": db.all(sql, (limit,)), "unread": db.scalar("SELECT COUNT(*) FROM notifications WHERE read_at IS NULL")}

    @api.post("/api/notifications/{nid}/read")
    async def notif_read(nid: int):
        A().db.execute("UPDATE notifications SET read_at = ? WHERE id = ?", (utcnow(), nid))
        return {"ok": True}

    @api.post("/api/notifications/read-all")
    async def notif_read_all():
        A().db.execute("UPDATE notifications SET read_at = ? WHERE read_at IS NULL", (utcnow(),))
        return {"ok": True}

    @api.delete("/api/notifications")
    async def notif_clear():
        A().db.execute("DELETE FROM notifications WHERE read_at IS NOT NULL")
        return {"ok": True}

    # ------------------------------------------------------------------ settings & AI
    @api.get("/api/settings")
    async def settings():
        a = A()
        db = a.db
        from ..matching.scorer import DEFAULT_WEIGHTS

        return {
            "ai": {**(db.get_setting("ai") or {"provider": "none"}), "api_key_configured": a.secrets.has("ai:api_key")},
            "monitor": {"enabled": True, "interval_hours": 24, "saved_interval_hours": 6, "batch": 30, **(db.get_setting("monitor") or {})},
            "scoring_weights": {**DEFAULT_WEIGHTS, **(db.get_setting("scoring_weights") or {})},
            "notifications": notif.prefs(db), "notification_types": notif.TYPES,
            "per_source_limit": db.get_setting("per_source_limit", 200), "source_concurrency": db.get_setting("source_concurrency", 3),
            "company_research_per_scan": db.get_setting("company_research_per_scan", 8),
            "auto_add_discovered_boards": db.get_setting("auto_add_discovered_boards", True),
            "desktop_notifications_muted": db.get_setting("desktop_notifications_muted", False),
            "paused": a.scheduler.paused, "data_dir": str(a.paths.root), "secret_backend": a.secrets.backend,
        }

    @api.put("/api/settings")
    async def settings_update(data: dict = Body(...)):
        a = A()
        db = a.db
        if "ai" in data:
            ai = {k: v for k, v in (data["ai"] or {}).items() if k in ("provider", "base_url", "model", "embed_model", "external_consent", "timeout",
                                                                        "use_for_resume", "use_for_jobs", "use_embeddings")}
            if ai.get("provider") not in (None, "none", "ollama", "openai_compatible"):
                raise HTTPException(400, "unknown AI provider")
            if ai.get("base_url") and not str(ai["base_url"]).startswith(("http://", "https://")):
                raise HTTPException(400, "AI base URL must start with http:// or https://")
            if ai.get("base_url") and not is_local_url(ai["base_url"]) and not ai.get("external_consent"):
                ai["external_consent"] = False
            db.set_setting("ai", ai)
            if "api_key" in (data["ai"] or {}):
                a.secrets.set("ai:api_key", (data["ai"]["api_key"] or "").strip() or None)
        if "monitor" in data:
            m = data["monitor"] or {}
            db.set_setting("monitor", {"enabled": bool(m.get("enabled", True)), "interval_hours": max(1.0, float(m.get("interval_hours", 24))),
                                       "saved_interval_hours": max(1.0, float(m.get("saved_interval_hours", 6))),
                                       "batch": max(1, min(200, int(m.get("batch", 30))))})
        if "scoring_weights" in data:
            w = {k: max(0.0, min(100.0, float(v))) for k, v in (data["scoring_weights"] or {}).items()}
            db.set_setting("scoring_weights", w)
            asyncio.create_task(_rescore(a))
        if "notifications" in data:
            db.set_setting("notification_prefs", data["notifications"])
        for k, lo, hi in (("per_source_limit", 10, 1000), ("source_concurrency", 1, 6), ("company_research_per_scan", 0, 50)):
            if k in data:
                db.set_setting(k, max(lo, min(hi, int(data[k]))))
        for k in ("auto_add_discovered_boards", "desktop_notifications_muted"):
            if k in data:
                db.set_setting(k, bool(data[k]))
        return await settings()

    @api.get("/api/ai/status")
    async def ai_status():
        a = A()
        ai = a.ai()
        return {"hardware": await asyncio.to_thread(hardware_summary), "provider": await ai.status(), "enabled": ai.enabled,
                "label": ai.label}

    @api.post("/api/notifications/test")
    async def notif_test():
        notif.desktop_notify("JobHunt Agent", "Desktop notifications are working.")
        return {"ok": True}

    # ------------------------------------------------------------------ data management
    @api.post("/api/backup")
    async def backup():
        a = A()
        p = await asyncio.to_thread(backup_svc.create_backup, a.db, a.paths)
        return {"path": str(p), "size": p.stat().st_size}

    @api.get("/api/backups")
    async def backups():
        a = A()
        return [{"name": f.name, "path": str(f), "size": f.stat().st_size, "modified": f.stat().st_mtime}
                for f in sorted(a.paths.backups.glob("*.zip"), key=lambda x: x.stat().st_mtime, reverse=True)]

    @api.post("/api/restore")
    async def restore(file: UploadFile = File(None), path: str | None = Form(None)):
        a = A()
        if a.scanner.running:
            raise HTTPException(409, "Stop the running scan before restoring")
        if file is not None:
            tmp = a.paths.backups / f"upload-{utcnow().replace(':', '')}.zip"
            tmp.write_bytes(await file.read())
            src = tmp
        elif path:
            src = Path(path)
            if src.parent.resolve() != a.paths.backups.resolve():
                raise HTTPException(400, "Choose a backup from the backups list or upload a file")
        else:
            raise HTTPException(400, "No backup provided")
        try:
            return await asyncio.to_thread(backup_svc.restore_backup, a, src)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @api.get("/api/export/{fmt}")
    async def export(fmt: str):
        a = A()
        if fmt not in ("json", "csv"):
            raise HTTPException(404, "unknown format")
        data = await asyncio.to_thread(backup_svc.export_json if fmt == "json" else backup_svc.export_jobs_csv, a.db)
        out_dir = Path(os.environ.get("JOBAGENT_EXPORT_DIR") or ("" if IS_ANDROID else user_downloads_dir()) or a.paths.root)
        if not out_dir.exists():
            out_dir = a.paths.root
        name = f"jobhunt-export-{utcnow()[:19].replace(':', '').replace('-', '')}.{fmt}"
        (out_dir / name).write_bytes(data)
        return {"path": str(out_dir / name), "size": len(data)}

    @api.post("/api/import/json")
    async def import_json(file: UploadFile = File(...)):
        a = A()
        data = await file.read(200 * 1024 * 1024)
        try:
            stats = await asyncio.to_thread(backup_svc.import_json, a.db, data)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        asyncio.create_task(_rescore(a))
        return stats

    @api.delete("/api/data/{what}")
    async def delete_data(what: str, confirm: str = ""):
        a = A()
        if confirm != "DELETE":
            raise HTTPException(400, "Confirmation required")
        db = a.db
        if what == "applications":
            db.execute("DELETE FROM applications")
        elif what == "jobs":
            with db.transaction():
                db.execute("DELETE FROM notifications")
                db.execute("DELETE FROM contacts")
                db.execute("DELETE FROM applications")
                db.execute("DELETE FROM jobs")
                db.execute("DELETE FROM embeddings")
        elif what == "profiles":
            for r in db.all("SELECT id FROM resumes"):
                a.profiles.delete_resume(r["id"], delete_profiles=True)
            db.execute("DELETE FROM profiles")
        elif what == "all":
            for r in db.all("SELECT id FROM resumes"):
                a.profiles.delete_resume(r["id"], delete_profiles=True)
            with db.transaction():
                for t in ("notifications", "contacts", "application_events", "applications", "job_status_history", "job_sources", "jobs",
                          "embeddings", "companies", "profiles", "scan_source_runs", "scan_runs"):
                    db.execute(f"DELETE FROM {t}")
        else:
            raise HTTPException(404, "unknown data type")
        return {"ok": True}

    @api.post("/api/open")
    async def open_target(data: dict = Body(...)):
        """Open an http(s) URL in the system browser, or reveal an app folder."""
        a = A()
        url = data.get("url")
        if url:
            if not str(url).startswith(("http://", "https://")):
                raise HTTPException(400, "only http(s) URLs can be opened")
            if IS_ANDROID:
                return {"ok": False, "open_in_client": True}  # the Android shell hands the link to the browser
            webbrowser.open(url)
            return {"ok": True}
        folder = data.get("folder")
        targets = {"data": a.paths.root, "backups": a.paths.backups, "logs": a.paths.logs, "downloads": Path(user_downloads_dir())}
        if folder not in targets:
            raise HTTPException(400, "unknown folder")
        p = str(targets[folder])
        if IS_ANDROID:
            raise HTTPException(400, f"Folders can't be opened on Android. Location: {p}")
        if sys.platform == "darwin":
            subprocess.Popen(["open", p])
        elif sys.platform == "win32":
            subprocess.Popen(["explorer", p])
        else:
            subprocess.Popen(["xdg-open", p])
        return {"ok": True}

    @api.get("/api/logs")
    async def logs_tail(lines: int = 200):
        f = A().paths.logs / "jobagent.log"
        if not f.exists():
            return {"lines": []}
        return {"lines": f.read_text(encoding="utf-8", errors="replace").splitlines()[-min(lines, 2000):]}

    # ------------------------------------------------------------------ static SPA
    static_root = Path(str(resources.files("jobagent").joinpath("static")))

    @api.get("/{full_path:path}")
    async def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404)
        target = (static_root / full_path).resolve()
        if full_path and target.is_file() and static_root.resolve() in target.parents:
            return FileResponse(target)
        index = static_root / "index.html"
        if index.exists():
            return FileResponse(index, headers={"Cache-Control": "no-store"})
        return Response("<h1>JobHunt Agent</h1><p>UI not built. Run <code>npm run build</code>.</p>", media_type="text/html")

    return api


# ---------------------------------------------------------------------- helpers

_JOB_SELECT = ("SELECT j.id, j.kind, j.title, j.company_name, j.company_id, j.location_text, j.work_mode, j.employment_type, j.experience_min, "
               "j.experience_max, j.seniority, j.salary_min, j.salary_max, j.salary_currency, j.salary_period, j.salary_text, j.match_score, "
               "j.match_method, j.primary_source, j.posted_at, j.first_seen_at, j.last_seen_at, j.status, j.status_confidence, j.status_reason, "
               "j.seen_by_user_at, j.apply_url, j.author_name, j.data_completeness, j.quality_flags_json, j.visa_sponsorship, "
               "(SELECT COUNT(*) FROM job_sources s WHERE s.job_id = j.id) AS source_count, "
               "(SELECT GROUP_CONCAT(DISTINCT s.source) FROM job_sources s WHERE s.job_id = j.id) AS source_ids, "
               "(SELECT s.url FROM job_sources s WHERE s.job_id = j.id ORDER BY s.id LIMIT 1) AS original_url, "
               "c.logo_url, a.status AS application_status, a.id AS application_id "
               "FROM jobs j LEFT JOIN companies c ON c.id = j.company_id LEFT JOIN applications a ON a.job_id = j.id")

_SOURCE_LABELS = {"linkedin_search": "LinkedIn (search index)", "manual_import": "Imported", "url_import": "Imported URL",
                  "email_linkedin": "LinkedIn alert e-mail", "email_naukri": "Naukri alert e-mail", "email_indeed": "Indeed alert e-mail",
                  "email_glassdoor": "Glassdoor alert e-mail", "email_foundit": "Foundit alert e-mail", "email_instahyre": "Instahyre alert e-mail",
                  "email_wellfound": "Wellfound alert e-mail", "email_cutshort": "Cutshort alert e-mail", "email_hirist": "Hirist alert e-mail",
                  "email_iimjobs": "iimjobs alert e-mail"}


def _source_label(sid: str) -> str:
    return _SOURCE_LABELS.get(sid, sid.replace("_", " ").title())


def _job_card(r: dict) -> dict:
    flags = loads(r.pop("quality_flags_json", None), []) or []
    r["warnings"] = [f for f in flags if f.get("severity") in ("warning", "high")]
    r["is_new"] = r.get("seen_by_user_at") is None
    r["sources"] = [s for s in (r.pop("source_ids", None) or "").split(",") if s]
    r["source_labels"] = [_source_label(s) for s in r["sources"]]
    return r


def _scan_state(a: App) -> dict:
    cur = a.scanner.current
    return {"running": a.scanner.running, "current": {**cur, "elapsed": None} if cur else None, "paused": a.scheduler.paused,
            "last": a.db.one("SELECT id, status, started_at, finished_at, fetched, new_jobs, duplicates, filtered_out, errors FROM scan_runs ORDER BY id DESC LIMIT 1"),
            "monitor_running": a.scheduler.monitor_running}


async def _rescore(a: App) -> None:
    try:
        n = await asyncio.to_thread(a.scanner.rescore_all)
        log.info("rescored %s jobs", n)
    except Exception:  # noqa: BLE001
        log.exception("rescore failed")


async def _ingest_imports(a: App, raws: list) -> dict:
    prof = a.profiles.active() or {}
    sc = Scorer(prof, search_profiles.effective_prefs(search_profiles.get(a.db)["prefs"], prof), a.db.get_setting("scoring_weights") or None)

    def work():
        ing = Ingestor(a.db)
        out = {"imported": len(raws), "new": 0, "duplicates": 0, "jobs": []}
        for raw in raws:
            nj = normalize(raw, extra_skills=prof.get("skills") or [])
            r = ing.ingest(nj)
            job = a.db.one("SELECT * FROM jobs WHERE id = ?", (r.job_id,))
            if r.outcome in ("new", "reopened_new"):
                out["new"] += 1
                m = sc.score(job)
                a.db.update("jobs", r.job_id, {"match_score": m["score"], "match_json": dumps(m), "match_method": m["method"],
                                               "match_profile_version": sc.version, "quality_flags_json": dumps(assess(job)),
                                               "profile_match": 1, "profile_mismatch": None})
            else:
                out["duplicates"] += 1
            out["jobs"].append({"id": r.job_id, "title": job["title"], "company": job.get("company_name"), "outcome": r.outcome,
                                "match_type": r.match_type, "reason": r.reason})
        return out

    return await asyncio.to_thread(work)
