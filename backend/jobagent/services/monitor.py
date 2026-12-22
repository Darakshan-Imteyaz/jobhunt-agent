"""Job status monitoring with evidence-based rules.

Never marks a job closed/expired because of a timeout, 401/403/429, CAPTCHA, robots.txt
restriction or a temporary server error. A 404/410 must be confirmed by a second check
at least an hour later before the job becomes ``unavailable``.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from ..db import Database, utcnow
from ..dedup.normalize import domain_of
from ..util.http import FetchError, Http
from ..util.text import iso_to_dt
from .notifications import notify

log = logging.getLogger(__name__)

CLOSED_TEXT = re.compile(
    r"(no longer accepting applications|this (?:job|position|role|vacancy|posting) (?:is|has been) (?:no longer available|closed|filled|expired|removed)|"
    r"(?:job|position|posting|vacancy) (?:has )?(?:expired|been filled|is closed)|applications? (?:are |is )?(?:now )?closed|"
    r"the job you are looking for (?:is no longer|was not found|doesn't exist)|sorry,? this job (?:is|has)|position has been filled|"
    r"this job has expired|job not found|we couldn'?t find (?:this|the) job|listing (?:has )?expired|recruitment (?:has )?closed)", re.I)
BLOCK_TEXT = re.compile(r"(captcha|are you a robot|verify you are human|access denied|cf-chl|just a moment\.\.\.|unusual traffic)", re.I)
AUTH_TEXT = re.compile(r"(sign in to (?:view|continue)|log ?in to (?:view|continue)|please log in)", re.I)
UNCHECKABLE = ("linkedin.com", "indeed.com", "glassdoor.com", "naukri.com", "wellfound.com", "instahyre.com")


@dataclass
class Check:
    status: str | None          # new status or None = keep current
    result: str                 # ok | not_found | closed_text | blocked | timeout | error | redirect | robots | auth | restricted | expired | api
    reason: str
    confidence: float
    evidence_url: str | None
    pending_404: int | None = None


async def check_job(http: Http, job: dict, sources: list[dict]) -> Check:
    now = datetime.now(timezone.utc)
    vt = iso_to_dt(job.get("valid_through"))
    if vt and vt < now:
        return Check("expired", "expired", f"Application deadline ({vt.date()}) has passed", 0.95, None)

    # 1. official ATS APIs (most reliable)
    for s in sources:
        sid = s.get("source_job_id") or ""
        if s["source"] == "greenhouse" and ":" in sid:
            token, jid = sid.split(":", 1)
            return await _api_check(http, f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs/{jid}", "Greenhouse", s.get("url"), job)
        if s["source"] == "lever" and ":" in sid:
            token, jid = sid.split(":", 1)
            return await _api_check(http, f"https://api.lever.co/v0/postings/{token}/{jid}", "Lever", s.get("url"), job)

    # 2. page check of the best non-restricted URL
    urls = []
    for s in sources:
        for u in (s.get("apply_url"), s.get("url")):
            if u and u not in urls:
                urls.append(u)
    if job.get("apply_url") and job["apply_url"] not in urls:
        urls.insert(0, job["apply_url"])
    checkable = [u for u in urls if not any((domain_of(u) or "").endswith(d) for d in UNCHECKABLE)]
    if not checkable:
        return Check(None, "restricted", "Source does not permit automated checks; open the original link to verify", 0.0, urls[0] if urls else None)
    url = checkable[0]
    try:
        r = await http.fetch_page(url, retries=1)
    except FetchError as e:
        if e.kind == "robots":
            return Check(None, "robots", "Site's robots.txt does not allow automated checks of this page", 0.0, url)
        if e.kind == "rate_limited":
            return Check(None, "blocked", "Rate-limited by the site; will retry later", 0.0, url)
        return Check(None, "timeout" if e.kind == "timeout" else "error", f"Temporary problem: {e}", 0.0, url)
    code = r.status_code
    text = r.text[:300000] if "text" in r.headers.get("content-type", "") or "json" in r.headers.get("content-type", "") else ""
    if code in (404, 410):
        return _not_found(job, url, code)
    if code in (401, 407) or (code == 200 and AUTH_TEXT.search(text[:20000]) and not CLOSED_TEXT.search(text)):
        return Check(None, "auth", "Page requires sign-in; status cannot be verified automatically", 0.0, url)
    if code in (403, 429) or code >= 500 or BLOCK_TEXT.search(text[:20000]):
        return Check(None, "blocked", f"Site blocked or failed the check (HTTP {code}); status unchanged", 0.0, url)
    if CLOSED_TEXT.search(text):
        m = CLOSED_TEXT.search(text)
        return Check("closed", "closed_text", f"Listing page says: “{m.group(0)}”", 0.85, str(r.url))
    from ..connectors.imports import find_jobpostings

    postings = find_jobpostings(text) if text else []
    for d in postings:
        vt2 = iso_to_dt(str(d.get("validThrough") or "")) if d.get("validThrough") else None
        if vt2 and vt2 < now:
            return Check("expired", "expired", f"Listing's validThrough date ({vt2.date()}) has passed", 0.9, str(r.url))
    final = str(r.url)
    if _redirected_away(url, final):
        return Check("requires_verification", "redirect", f"Original link now redirects to a generic page ({final})", 0.5, final)
    conf = 0.85 if postings else 0.65
    return Check("active", "ok", "Listing page is reachable and shows no closure notice" + (" (structured job data present)" if postings else ""), conf, final)


async def _api_check(http: Http, api_url: str, name: str, public_url: str | None, job: dict) -> Check:
    try:
        r = await http.get(api_url, retries=1)
    except FetchError as e:
        return Check(None, "timeout" if e.kind == "timeout" else "error", f"Temporary problem contacting {name}: {e}", 0.0, public_url)
    if r.status_code in (404, 410):
        return Check("closed", "api", f"Job no longer exists on the official {name} board", 0.92, public_url, pending_404=0)
    if r.status_code == 200:
        return Check("active", "api", f"Job is listed on the official {name} board", 0.95, public_url, pending_404=0)
    return Check(None, "error", f"{name} API returned HTTP {r.status_code}; status unchanged", 0.0, public_url)


def _not_found(job: dict, url: str, code: int) -> Check:
    prev = int(job.get("pending_404") or 0)
    last = iso_to_dt(job.get("status_checked_at"))
    if prev >= 1 and last and datetime.now(timezone.utc) - last >= timedelta(hours=1):
        return Check("unavailable", "not_found", f"Listing returned HTTP {code} on two checks", 0.8, url, pending_404=prev + 1)
    return Check(None, "not_found", f"Listing returned HTTP {code}; will re-check before changing status", 0.0, url, pending_404=max(prev, 0) + 1)


def _redirected_away(orig: str, final: str) -> bool:
    a, b = urlsplit(orig), urlsplit(final)
    if a.path.rstrip("/") == b.path.rstrip("/"):
        return False
    orig_ids = set(re.findall(r"\d{4,}|[0-9a-f]{8}-[0-9a-f\-]{27}", orig))
    if orig_ids and any(i in final for i in orig_ids):
        return False
    depth_b = len([p for p in b.path.split("/") if p])
    return depth_b <= 1 or bool(re.search(r"/(careers?|jobs?|search|404|not-found|error)/?$", b.path, re.I))


def apply_check(db: Database, job: dict, chk: Check) -> bool:
    """Persist a check. Returns True when the status changed."""
    now = utcnow()
    upd: dict = {"status_checked_at": now}
    if chk.pending_404 is not None:
        upd["pending_404"] = chk.pending_404
    changed = False
    if chk.status and chk.status != job["status"]:
        upd.update(status=chk.status, status_reason=chk.reason, status_confidence=chk.confidence, status_changed_at=now,
                   status_source="monitor")
        changed = True
    elif chk.status:
        upd.update(status_reason=chk.reason, status_confidence=chk.confidence)
    elif job["status"] == "unknown" and chk.result in ("restricted", "robots", "auth"):
        upd.update(status_reason=chk.reason)
    if chk.status == "active":
        upd["last_verified_active_at"] = now
    with db.transaction():
        db.update("jobs", job["id"], upd)
        db.insert("job_status_history", {
            "job_id": job["id"], "status": chk.status or job["status"], "previous_status": job["status"],
            "reason": chk.reason, "confidence": chk.confidence, "evidence_url": chk.evidence_url, "check_result": chk.result,
            "checked_at": now})
    if changed:
        app = db.one("SELECT status FROM applications WHERE job_id = ?", (job["id"],))
        if app:
            notify(db, "status_change", f"{job['title']} is now {chk.status.replace('_', ' ')}",
                   f"{job.get('company_name') or ''}: {chk.reason}", job["id"], f"status:{job['id']}:{chk.status}:{now[:13]}")
        if chk.result == "not_found" and app:
            notify(db, "broken_link", f"Application link broken: {job['title']}", chk.reason, job["id"], f"broken:{job['id']}")
    return changed


def jobs_due(db: Database, interval_hours: float, saved_interval_hours: float, limit: int) -> list[dict]:
    now = datetime.now(timezone.utc)
    cutoff = (now - timedelta(hours=interval_hours)).replace(microsecond=0).isoformat()
    cutoff_saved = (now - timedelta(hours=saved_interval_hours)).replace(microsecond=0).isoformat()
    return db.all(
        """SELECT j.*, a.status AS app_status FROM jobs j LEFT JOIN applications a ON a.job_id = j.id
           WHERE j.hidden = 0 AND j.status NOT IN ('closed','expired')
             AND ( (a.id IS NOT NULL AND a.status NOT IN ('rejected','not_interested','expired') AND (j.status_checked_at IS NULL OR j.status_checked_at < ?))
                OR (j.status_checked_at IS NULL OR j.status_checked_at < ?) )
           ORDER BY (a.id IS NOT NULL) DESC, COALESCE(j.match_score, 0) DESC, j.status_checked_at ASC
           LIMIT ?""",
        (cutoff_saved, cutoff, limit),
    )


async def run_monitor(db: Database, http: Http, limit: int = 40, only_ids: list[int] | None = None) -> dict:
    settings = db.get_setting("monitor", {}) or {}
    if only_ids:
        qs = ",".join("?" for _ in only_ids)
        jobs = db.all(f"SELECT * FROM jobs WHERE id IN ({qs})", tuple(only_ids))
    else:
        jobs = jobs_due(db, float(settings.get("interval_hours", 24)), float(settings.get("saved_interval_hours", 6)), limit)
    stats = {"checked": 0, "changed": 0, "unverifiable": 0}
    for job in jobs:
        sources = db.all("SELECT * FROM job_sources WHERE job_id = ?", (job["id"],))
        try:
            chk = await check_job(http, job, sources)
        except Exception as e:  # noqa: BLE001 - one bad page must not stop monitoring
            log.exception("status check failed for job %s", job["id"])
            chk = Check(None, "error", f"Check failed: {e.__class__.__name__}", 0.0, None)
        if apply_check(db, job, chk):
            stats["changed"] += 1
        if chk.status is None:
            stats["unverifiable"] += 1
        stats["checked"] += 1
    return stats


def close_missing_from_boards(db: Database, source: str, board_listings: dict[str, set[str]]) -> int:
    """Official board fully fetched: active jobs from that board that are no longer listed are closed."""
    closed = 0
    for board, listed in board_listings.items():
        rows = db.all("SELECT js.source_job_id, j.* FROM job_sources js JOIN jobs j ON j.id = js.job_id "
                      "WHERE js.source = ? AND js.board = ? AND j.status NOT IN ('closed','expired')", (source, board))
        missing = [r for r in rows if r["source_job_id"] not in listed]
        if not listed and len(missing) > 5:
            log.warning("board %s/%s returned no jobs; skipping closure inference", source, board)
            continue
        for r in missing:
            chk = Check("closed", "board_removed", f"No longer listed on the official {source} board '{board}'", 0.9, None, pending_404=0)
            job = dict(r)
            if apply_check(db, job, chk):
                closed += 1
    return closed


def history(db: Database, job_id: int) -> list[dict]:
    return db.all("SELECT * FROM job_status_history WHERE job_id = ? ORDER BY checked_at DESC, id DESC LIMIT 100", (job_id,))
