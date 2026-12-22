"""Idempotent, transactional job ingestion with cross-source duplicate detection.

Decision order for every incoming job (inside one ``BEGIN IMMEDIATE`` transaction):

1. ``(source, source_job_id)`` already known      -> same record (exact)
2. normalised listing/apply URL already known      -> same record (exact)
3. fuzzy match against same-company jobs (or identical content for company-less posts)
   using requisition IDs, title, location, employment type, seniority, experience and
   description containment                         -> same record (with confidence)
4. otherwise                                       -> new canonical job

Hard conflicts (different requisition IDs, cities, employment types, seniority or
experience bands) always prevent a merge, so genuinely different vacancies at the same
company are never collapsed.
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import timedelta

from ..util.fuzz import fuzz

from ..db import Database, dumps, loads, utcnow
from ..models import IngestResult, NormalizedJob
from ..nlp.extract import role_family_for_title
from ..util.text import iso_to_dt
from .fingerprint import hamming, text_similarity
from .normalize import domain_of, locations_compatible, parse_location, title_seniority

log = logging.getLogger(__name__)

CLOSED_STATES = {"closed", "expired", "unavailable"}
ATS_SOURCES = {"greenhouse", "lever", "ashby", "recruitee", "personio", "workable"}
DUP_THRESHOLD = 0.82
REOPEN_AS_NEW_AFTER = timedelta(days=21)


@dataclass
class MatchDecision:
    job: dict
    score: float
    reasons: list[str]


def _norm_req(r: str | None) -> str | None:
    if not r:
        return None
    return "".join(ch for ch in r.upper() if ch.isalnum()).lstrip("0") or None


def _job_location(job: dict) -> dict:
    loc = parse_location(job.get("location_text"))
    if job.get("work_mode") == "remote":
        loc["remote"] = True
    return loc


def hard_conflict(nj: NormalizedJob, job: dict) -> str | None:
    """Facts that prove two records are different vacancies, whatever else matches."""
    ra, rb = _norm_req(nj.requisition_id), _norm_req(job.get("requisition_id"))
    if ra and rb and ra != rb:
        return "different requisition IDs"
    if nj.employment_type and job.get("employment_type") and nj.employment_type != job["employment_type"]:
        return "different employment types"
    if locations_compatible(nj.location, _job_location(job)) == 0.0:
        return "different locations"
    if nj.work_mode and job.get("work_mode") and {nj.work_mode, job["work_mode"]} == {"remote", "onsite"}:
        return "remote vs on-site"
    sa, sb = title_seniority(nj.title_key), title_seniority(job.get("title_key") or "")
    if sa is not None and sb is not None and sa != sb:
        return "different seniority"
    ea, eb = nj.experience_min, job.get("experience_min")
    if ea is not None and eb is not None and abs(ea - eb) >= 2:
        return "different experience requirements"
    return None


def compare(nj: NormalizedJob, job: dict) -> MatchDecision | None:
    """Return a decision if ``job`` is plausibly the same vacancy, else None."""
    reasons: list[str] = []
    if hard_conflict(nj, job):
        return None
    ra, rb = _norm_req(nj.requisition_id), _norm_req(job.get("requisition_id"))
    if ra and rb and nj.company_key and nj.company_key == job.get("company_key"):
        return MatchDecision(job, 0.98, [f"same requisition ID {nj.requisition_id}"])
    loc_score = locations_compatible(nj.location, _job_location(job))

    # ---- similarity -------------------------------------------------------------------
    ta, tb = nj.title_key, job.get("title_key") or ""
    if not ta or not tb:
        return None
    title_sim = (fuzz.token_set_ratio(ta, tb) + fuzz.token_sort_ratio(ta, tb)) / 200.0
    desc_sim = text_similarity(nj.description, job.get("description") or "")
    sim_dist = hamming(nj.simhash, job.get("simhash"))

    if title_sim < 0.8:
        # Re-titled postings with the same text are merged only within the same role family,
        # so shared company boilerplate can't collapse e.g. frontend and backend openings.
        fa, fb = role_family_for_title(nj.title), role_family_for_title(job.get("title") or "")
        if not (desc_sim is not None and desc_sim >= 0.92 and title_sim >= 0.6 and fa and fa == fb):
            return None
    score = 0.45 * title_sim
    reasons.append(f"title similarity {title_sim:.2f}")
    if loc_score is None:
        score += 0.10
        reasons.append("location unknown on one side")
    else:
        score += 0.25 * loc_score
        reasons.append(f"location compatibility {loc_score:.2f}")
    if desc_sim is None:
        if sim_dist is not None and sim_dist <= 3:
            score += 0.30
            reasons.append("near-identical content fingerprint")
        else:
            score += 0.15
            reasons.append("description unavailable for comparison")
    else:
        score += 0.30 * desc_sim
        reasons.append(f"description containment {desc_sim:.2f}")
        if desc_sim < 0.35 and len(nj.description) > 400 and len(job.get("description") or "") > 400:
            return None  # same title, clearly different job text -> different vacancy
    if ra and rb is None or rb and ra is None:
        reasons.append("requisition ID only on one side")
    return MatchDecision(job, round(min(score, 0.99), 3), reasons)


class Ingestor:
    def __init__(self, db: Database):
        self.db = db

    # ------------------------------------------------------------------ public API
    def ingest(self, nj: NormalizedJob, scan_id: int | None = None) -> IngestResult:
        now = utcnow()
        raw = nj.raw
        with self.db.transaction():
            # 1. exact source identity
            row = self.db.one(
                "SELECT job_id FROM job_sources WHERE source = ? AND source_job_id = ?",
                (raw.source, raw.source_job_id),
            )
            if row:
                self._touch_source(row["job_id"], nj, now)
                return self._seen_again(row["job_id"], nj, now, "source_id", 1.0, "same source identifier")

            # 2. URL identity (listing URL or apply URL, both directions)
            keys = [k for k in (nj.url_key, nj.apply_url_key) if k]
            if keys:
                qs = ",".join("?" for _ in keys)
                row = self.db.one(
                    f"SELECT job_id FROM job_sources WHERE url_key IN ({qs}) OR apply_url_key IN ({qs}) LIMIT 1",
                    (*keys, *keys),
                )
                if row and self._url_match_is_safe(row["job_id"], nj):
                    self._attach_source(row["job_id"], nj, now, "url", 0.99)
                    return self._seen_again(row["job_id"], nj, now, "url", 0.99, "same normalised URL")

            # 3. fuzzy candidates
            decision = self._best_candidate(nj)
            if decision and decision.score >= DUP_THRESHOLD:
                job = decision.job
                if job["status"] in CLOSED_STATES and self._is_new_vacancy_after_close(job, nj):
                    job_id = self._insert_job(nj, now, scan_id, previous_job_id=job["id"])
                    self._attach_source(job_id, nj, now, "original", 1.0)
                    return IngestResult(job_id, "reopened_new", "original", 1.0,
                                        f"matches closed job #{job['id']} but posted after closure -> treated as a new vacancy")
                self._attach_source(job["id"], nj, now, "fuzzy", decision.score)
                return self._seen_again(job["id"], nj, now, "fuzzy", decision.score, "; ".join(decision.reasons))

            # 4. new canonical job
            job_id = self._insert_job(nj, now, scan_id)
            self._attach_source(job_id, nj, now, "original", 1.0)
            return IngestResult(job_id, "new", "original", 1.0, "no existing match")

    # ------------------------------------------------------------------ internals
    def _url_match_is_safe(self, job_id: int, nj: NormalizedJob) -> bool:
        """A shared URL is only trusted if it isn't a generic page shared by different vacancies."""
        job = self.db.one("SELECT * FROM jobs WHERE id = ?", (job_id,))
        if not job:
            return False
        if nj.company_key and job["company_key"] and nj.company_key != job["company_key"]:
            return False
        if hard_conflict(nj, job):
            return False
        if nj.title_key and job["title_key"]:
            return fuzz.token_set_ratio(nj.title_key, job["title_key"]) >= 60
        return True

    def _best_candidate(self, nj: NormalizedJob) -> MatchDecision | None:
        if nj.company_key:
            cands = self.db.all(
                "SELECT * FROM jobs WHERE company_key = ? ORDER BY last_seen_at DESC LIMIT 400", (nj.company_key,)
            )
        else:
            cands = self.db.all(
                "SELECT * FROM jobs WHERE (content_hash IS NOT NULL AND content_hash = ?) OR (simhash IS NOT NULL AND simhash = ?) "
                "OR (company_key IS NULL AND title_key = ?) LIMIT 100",
                (nj.content_hash, nj.simhash, nj.title_key),
            )
        best: MatchDecision | None = None
        for job in cands:
            if not nj.company_key:
                # Company-less records (e.g. hiring posts) need near-identical content.
                same_hash = bool(nj.content_hash and nj.content_hash == job.get("content_hash"))
                dist = hamming(nj.simhash, job.get("simhash"))
                if not same_hash and (dist is None or dist > 3):
                    continue
            d = compare(nj, job)
            if d and (best is None or d.score > best.score):
                best = d
        return best

    def _is_new_vacancy_after_close(self, job: dict, nj: NormalizedJob) -> bool:
        closed_at = iso_to_dt(job.get("status_changed_at"))
        if not closed_at:
            return False
        posted = iso_to_dt(nj.posted_at)
        if posted and posted > closed_at:
            return True
        from datetime import datetime, timezone

        return datetime.now(timezone.utc) - closed_at > REOPEN_AS_NEW_AFTER

    def _ensure_company(self, nj: NormalizedJob, now: str) -> int | None:
        if not nj.company_key:
            return None
        row = self.db.one("SELECT id, website, logo_url FROM companies WHERE company_key = ?", (nj.company_key,))
        website = nj.raw.company_website
        ats = (nj.raw.source, nj.raw.board) if nj.raw.board and nj.raw.source in ATS_SOURCES else (None, None)
        if row:
            upd = {}
            if ats[0] and not self.db.scalar("SELECT ats_type FROM companies WHERE id = ?", (row["id"],)):
                upd.update(ats_type=ats[0], ats_token=ats[1])
            if website and not row["website"]:
                upd.update(website=website, domain=domain_of(website))
            if nj.raw.company_logo and not row["logo_url"]:
                upd["logo_url"] = nj.raw.company_logo
            if upd:
                upd["updated_at"] = now
                self.db.update("companies", row["id"], upd)
            return row["id"]
        return self.db.insert("companies", {
            "name": nj.company_name, "company_key": nj.company_key, "website": website,
            "domain": domain_of(website), "logo_url": nj.raw.company_logo, "ats_type": ats[0], "ats_token": ats[1],
            "created_at": now, "updated_at": now,
        })

    def _initial_status(self, nj: NormalizedJob, now: str) -> tuple[str, str, float]:
        vt = iso_to_dt(nj.valid_through)
        from datetime import datetime, timezone

        if vt and vt < datetime.now(timezone.utc):
            return "expired", "validThrough date in the listing is in the past", 0.9
        if not nj.raw.live_listing:
            return "unknown", f"Discovered via {nj.raw.source} (index/alert/import); original listing not verified", 0.3
        return "active", f"Currently listed on {nj.raw.source}", 0.8

    def _insert_job(self, nj: NormalizedJob, now: str, scan_id: int | None, previous_job_id: int | None = None) -> int:
        company_id = self._ensure_company(nj, now)
        status, reason, conf = self._initial_status(nj, now)
        sal = nj.salary or {}
        job_id = self.db.insert("jobs", {
            "kind": nj.raw.kind, "title": nj.title, "title_key": nj.title_key, "company_id": company_id,
            "company_name": nj.company_name, "company_key": nj.company_key, "location_text": nj.location_text,
            "location_key": nj.location.get("key"), "country": nj.location.get("country"), "city": nj.location.get("city"),
            "work_mode": nj.work_mode, "employment_type": nj.employment_type, "experience_min": nj.experience_min,
            "experience_max": nj.experience_max, "seniority": nj.seniority, "salary_min": sal.get("min"),
            "salary_max": sal.get("max"), "salary_currency": sal.get("currency"), "salary_period": sal.get("period"),
            "salary_text": sal.get("text"), "description_html": nj.description_html, "description": nj.description,
            "skills_json": dumps(nj.skills), "requisition_id": nj.requisition_id, "department": nj.raw.department,
            "visa_sponsorship": nj.visa_sponsorship, "apply_url": nj.apply_url or nj.url, "primary_source": nj.raw.source,
            "author_name": nj.raw.author_name, "author_url": nj.raw.author_url, "posted_at": nj.posted_at,
            "valid_through": nj.valid_through, "first_seen_at": now, "last_seen_at": now, "updated_at": now,
            "content_hash": nj.content_hash, "simhash": nj.simhash, "status": status, "status_reason": reason,
            "status_confidence": conf, "status_source": nj.raw.source, "status_checked_at": now, "status_changed_at": now,
            "last_verified_active_at": now if status == "active" else None, "first_scan_id": scan_id,
            "previous_job_id": previous_job_id, "data_completeness": nj.raw.completeness,
        })
        self.db.insert("job_status_history", {
            "job_id": job_id, "status": status, "previous_status": None, "reason": reason, "confidence": conf,
            "evidence_url": nj.url, "check_result": "feed", "checked_at": now,
        })
        self._store_raw_contacts(job_id, company_id, nj, now)
        return job_id

    def _attach_source(self, job_id: int, nj: NormalizedJob, now: str, match_type: str, conf: float) -> None:
        raw = nj.raw
        values = {
            "job_id": job_id, "source": raw.source, "source_job_id": raw.source_job_id, "url": nj.url,
            "url_key": nj.url_key, "apply_url": nj.apply_url, "apply_url_key": nj.apply_url_key, "board": raw.board,
            "match_type": match_type, "match_confidence": conf,
            "raw_json": dumps(raw.raw)[:200_000] if raw.raw is not None else None,
            "first_seen_at": now, "last_seen_at": now,
        }
        try:
            self.db.insert("job_sources", values)
        except sqlite3.IntegrityError:
            # URL already owned by another record (e.g. a shared generic page); keep the link without the key.
            values["url_key"] = None
            try:
                self.db.insert("job_sources", values)
            except sqlite3.IntegrityError:
                self._touch_source(job_id, nj, now)

    def _touch_source(self, job_id: int, nj: NormalizedJob, now: str) -> None:
        self.db.execute(
            "UPDATE job_sources SET last_seen_at = ?, board = COALESCE(board, ?) WHERE source = ? AND source_job_id = ?",
            (now, nj.raw.board, nj.raw.source, nj.raw.source_job_id),
        )

    def _seen_again(self, job_id: int, nj: NormalizedJob, now: str, match_type: str, conf: float, reason: str) -> IngestResult:
        job = self.db.one("SELECT * FROM jobs WHERE id = ?", (job_id,))
        upd: dict = {"last_seen_at": now}
        changed = False
        # fill missing fields; never overwrite known data with unknowns
        fill = {
            "company_name": nj.company_name, "location_text": nj.location_text, "work_mode": nj.work_mode,
            "employment_type": nj.employment_type, "experience_min": nj.experience_min, "experience_max": nj.experience_max,
            "seniority": nj.seniority, "requisition_id": nj.requisition_id, "department": nj.raw.department,
            "visa_sponsorship": nj.visa_sponsorship, "posted_at": nj.posted_at, "valid_through": nj.valid_through,
            "author_name": nj.raw.author_name, "author_url": nj.raw.author_url,
        }
        if nj.salary and job.get("salary_min") is None and job.get("salary_text") is None:
            fill.update(salary_min=nj.salary.get("min"), salary_max=nj.salary.get("max"),
                        salary_currency=nj.salary.get("currency"), salary_period=nj.salary.get("period"),
                        salary_text=nj.salary.get("text"))
        for k, v in fill.items():
            if v is not None and job.get(k) in (None, ""):
                upd[k] = v
                changed = True
        if not job.get("company_key") and nj.company_key:
            upd["company_key"] = nj.company_key
            upd["company_id"] = self._ensure_company(nj, now)
        old_desc = job.get("description") or ""
        if len(nj.description) > len(old_desc) * 1.2 and nj.raw.completeness == "full":
            upd.update(description=nj.description, description_html=nj.description_html, content_hash=nj.content_hash,
                       simhash=nj.simhash, skills_json=dumps(nj.skills), data_completeness="full")
            changed = True
        elif old_desc and nj.content_hash and job.get("content_hash") and nj.content_hash != job["content_hash"] \
                and job.get("primary_source") == nj.raw.source and len(nj.description) >= len(old_desc) * 0.8:
            # same source, materially edited description
            upd.update(description=nj.description, description_html=nj.description_html, content_hash=nj.content_hash,
                       simhash=nj.simhash, skills_json=dumps(nj.skills))
            changed = True
        if not job.get("apply_url") and (nj.apply_url or nj.url):
            upd["apply_url"] = nj.apply_url or nj.url
        # status: being listed in a live feed is evidence of activity
        if nj.raw.live_listing and match_type in ("source_id", "url", "fuzzy"):
            vt = iso_to_dt(nj.valid_through)
            from datetime import datetime, timezone

            if vt and vt < datetime.now(timezone.utc):
                pass
            elif job["status"] in CLOSED_STATES:
                new_status = "active" if match_type in ("source_id", "url") else "requires_verification"
                reason2 = (f"Listed again on {nj.raw.source}" if new_status == "active"
                           else f"Similar listing seen on {nj.raw.source} after it was marked {job['status']}")
                upd.update(status=new_status, status_reason=reason2, status_confidence=0.7 if new_status == "active" else 0.4,
                           status_changed_at=now, status_checked_at=now, status_source=nj.raw.source, pending_404=0)
                if new_status == "active":
                    upd["last_verified_active_at"] = now
                self.db.insert("job_status_history", {
                    "job_id": job_id, "status": new_status, "previous_status": job["status"], "reason": reason2,
                    "confidence": upd["status_confidence"], "evidence_url": nj.url, "check_result": "feed", "checked_at": now})
            elif job["status"] in ("active", "unknown", "requires_verification"):
                upd.update(last_verified_active_at=now, status_checked_at=now)
                if job["status"] != "active":
                    upd.update(status="active", status_reason=f"Currently listed on {nj.raw.source}", status_confidence=0.8,
                               status_changed_at=now, status_source=nj.raw.source)
                    self.db.insert("job_status_history", {
                        "job_id": job_id, "status": "active", "previous_status": job["status"],
                        "reason": f"Currently listed on {nj.raw.source}", "confidence": 0.8, "evidence_url": nj.url,
                        "check_result": "feed", "checked_at": now})
        if changed:
            upd["updated_at"] = now
        self.db.update("jobs", job_id, upd)
        self._store_raw_contacts(job_id, job.get("company_id") or upd.get("company_id"), nj, now)
        return IngestResult(job_id, "updated" if changed else "duplicate", match_type, conf, reason)

    def _store_raw_contacts(self, job_id: int, company_id: int | None, nj: NormalizedJob, now: str) -> None:
        """Contacts explicitly present in the source data (never guessed)."""
        from ..services.contacts import save_contact

        for c in nj.raw.contacts or []:
            save_contact(self.db, company_id=company_id, job_id=job_id, name=c.get("name"),
                         designation=c.get("designation"), email=c.get("email"), phone=c.get("phone"),
                         linkedin_url=c.get("linkedin_url"), source_url=c.get("source_url") or nj.url or "",
                         source=nj.raw.source, verification=c.get("verification", "publicly_listed"), now=now)


def merge_jobs(db: Database, keep_id: int, drop_id: int) -> None:
    """Manual merge (user says two records are the same vacancy). Keeps user data of both."""
    if keep_id == drop_id:
        return
    with db.transaction():
        db.execute("UPDATE job_sources SET job_id = ?, match_type = 'manual' WHERE job_id = ?", (keep_id, drop_id))
        db.execute("UPDATE contacts SET job_id = ? WHERE job_id = ?", (keep_id, drop_id))
        keep_app = db.one("SELECT id FROM applications WHERE job_id = ?", (keep_id,))
        drop_app = db.one("SELECT * FROM applications WHERE job_id = ?", (drop_id,))
        if drop_app and not keep_app:
            db.execute("UPDATE applications SET job_id = ? WHERE id = ?", (keep_id, drop_app["id"]))
        elif drop_app and keep_app:
            db.execute("UPDATE applications SET notes = notes || ? WHERE id = ?",
                       (f"\n\n[merged from job #{drop_id}] {drop_app['notes']}", keep_app["id"]))
        db.execute("UPDATE notifications SET job_id = ? WHERE job_id = ?", (keep_id, drop_id))
        db.execute("DELETE FROM jobs WHERE id = ?", (drop_id,))


def split_source(db: Database, job_source_id: int) -> int:
    """Undo a wrong merge: move one source link into its own canonical job (copy of fields)."""
    with db.transaction():
        src = db.one("SELECT * FROM job_sources WHERE id = ?", (job_source_id,))
        if not src:
            raise ValueError("source link not found")
        job = db.one("SELECT * FROM jobs WHERE id = ?", (src["job_id"],))
        cnt = db.scalar("SELECT COUNT(*) FROM job_sources WHERE job_id = ?", (job["id"],))
        if cnt <= 1:
            return job["id"]
        new = {k: v for k, v in job.items() if k not in ("id",)}
        now = utcnow()
        new.update(primary_source=src["source"], apply_url=src["apply_url"] or src["url"], first_seen_at=now,
                   updated_at=now, seen_by_user_at=now, match_score=None, match_json=None)
        new_id = db.insert("jobs", new)
        db.execute("UPDATE job_sources SET job_id = ?, match_type = 'manual_split' WHERE id = ?", (new_id, job_source_id))
        return new_id


def job_sources_for(db: Database, job_id: int) -> list[dict]:
    rows = db.all("SELECT id, source, source_job_id, url, apply_url, match_type, match_confidence, first_seen_at, last_seen_at "
                  "FROM job_sources WHERE job_id = ? ORDER BY first_seen_at", (job_id,))
    return rows


__all__ = ["Ingestor", "compare", "merge_jobs", "split_source", "job_sources_for", "loads"]
