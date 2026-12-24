"""Resume versions and the user-editable professional profile."""
from __future__ import annotations

import hashlib
import logging
import os
import re
from pathlib import Path

from ..ai.provider import AIProvider, AIUnavailable
from ..ai.tasks import enrich_profile
from ..db import Database, dumps, loads, utcnow
from ..nlp.extract import canonical_skill
from ..resume.extract import extract_text
from ..resume.parser import parse_resume

log = logging.getLogger(__name__)

EDITABLE = {"name", "email", "phone", "location", "links", "headline", "summary", "total_experience_years", "seniority",
            "skills", "soft_skills", "target_roles", "experience", "education", "certifications", "projects", "achievements",
            "industries", "languages", "locations", "avoid_internships"}
# The "job search basics" the user confirms; carried over when another resume version is uploaded.
BASICS = ("target_roles", "locations", "avoid_internships")


def profile_from_parsed(parsed: dict) -> dict:
    skills = list(dict.fromkeys((parsed["skills"].get("technical") or []) + (parsed["skills"].get("tools") or [])))
    # Search for the job titles actually on the resume; other suggestions are offered, not auto-enabled.
    roles = []
    for t in ([parsed.get("current_title")] if parsed.get("current_title") else []) + list(parsed.get("titles") or []):
        if t and t.lower() not in {x["title"].lower() for x in roles} and len(roles) < 3:
            roles.append({"title": t, "enabled": True, "origin": "resume"})
    return {
        "name": parsed.get("name"), "email": parsed.get("email"), "phone": parsed.get("phone"), "location": parsed.get("location"),
        "locations": parsed.get("locations") or {"countries": [], "cities": [], "remote": "my_countries", "anywhere": False},
        "avoid_internships": False,
        "links": parsed.get("links") or {}, "headline": parsed.get("current_title"), "summary": parsed.get("summary") or parsed.get("ai_summary") or "",
        "total_experience_years": parsed.get("total_experience_years"), "seniority": parsed.get("seniority"),
        "skills": skills, "soft_skills": parsed["skills"].get("soft") or [], "target_roles": roles,
        "experience": parsed.get("experience") or [], "education": parsed.get("education") or [],
        "certifications": parsed.get("certifications") or [], "projects": parsed.get("projects") or [],
        "achievements": parsed.get("achievements") or [], "industries": parsed.get("industries") or [],
        "languages": parsed.get("languages") or [], "suggested_roles": parsed.get("suggested_roles") or [],
        "analysis_method": parsed.get("method", "algorithmic"), "ai_model": parsed.get("ai_model"),
    }


def sanitize_profile(data: dict) -> dict:
    out = {k: v for k, v in data.items() if k in EDITABLE or k in ("suggested_roles", "analysis_method", "ai_model")}
    if "skills" in out:
        out["skills"] = list(dict.fromkeys(canonical_skill(str(s)) for s in out["skills"] if str(s).strip()))[:300]
    if "soft_skills" in out:
        out["soft_skills"] = list(dict.fromkeys(str(s).strip() for s in out["soft_skills"] if str(s).strip()))[:100]
    if "target_roles" in out:
        roles = []
        seen = set()
        for r in out["target_roles"]:
            if isinstance(r, str):
                r = {"title": r, "enabled": True}
            t = str(r.get("title") or "").strip()[:120]
            if t and t.lower() not in seen:
                seen.add(t.lower())
                roles.append({"title": t, "enabled": bool(r.get("enabled", True)), "origin": r.get("origin", "user"),
                              "reason": r.get("reason")})
        out["target_roles"] = roles[:30]
    if "locations" in out:
        from ..dedup.normalize import country_code

        loc = out["locations"] if isinstance(out["locations"], dict) else {}
        countries = []
        for c in loc.get("countries") or []:
            code = country_code(str(c)) or (str(c).upper() if len(str(c)) == 2 else None)
            if code and code not in countries:
                countries.append(code)
        cities = list(dict.fromkeys(str(c).strip()[:60] for c in loc.get("cities") or [] if str(c).strip()))[:20]
        out["locations"] = {"countries": countries[:30], "cities": cities,
                            "remote": loc.get("remote") if loc.get("remote") in ("my_countries", "none", "any") else "my_countries",
                            "anywhere": bool(loc.get("anywhere")) and not countries and not cities}
    if "avoid_internships" in out:
        out["avoid_internships"] = bool(out["avoid_internships"])
    if out.get("total_experience_years") not in (None, ""):
        try:
            out["total_experience_years"] = max(0.0, min(60.0, float(out["total_experience_years"])))
        except (TypeError, ValueError):
            out["total_experience_years"] = None
    for k in ("name", "email", "phone", "location", "headline", "seniority"):
        if k in out and out[k] is not None:
            out[k] = str(out[k])[:300]
    if "summary" in out and out["summary"]:
        out["summary"] = str(out["summary"])[:5000]
    return out


class ProfileService:
    def __init__(self, db: Database, resume_dir: Path):
        self.db = db
        self.resume_dir = resume_dir

    async def add_resume(self, data: bytes, filename: str, label: str | None, ai: AIProvider | None) -> dict:
        kind, text = extract_text(data, filename)
        fhash = hashlib.sha256(data).hexdigest()
        existing = self.db.one("SELECT id FROM resumes WHERE file_hash = ?", (fhash,))
        if existing:
            prof = self.db.one("SELECT * FROM profiles WHERE resume_id = ? ORDER BY id DESC LIMIT 1", (existing["id"],))
            return {"resume_id": existing["id"], "profile_id": prof["id"] if prof else None, "duplicate": True}
        parsed = parse_resume(text)
        ai_note = None
        if ai and ai.enabled:
            try:
                parsed = await enrich_profile(ai, text, parsed)
            except AIUnavailable as e:
                ai_note = f"AI analysis unavailable, used algorithmic parser: {e}"
        safe_name = re.sub(r"[^\w.\-]+", "_", Path(filename).name)[:80]
        stored = self.resume_dir / f"{fhash[:16]}_{safe_name}"
        stored.write_bytes(data)
        try:
            os.chmod(stored, 0o600)
        except OSError:
            pass
        now = utcnow()
        data_new = profile_from_parsed(parsed)
        prev = self.active()
        if prev:  # keep what the user already confirmed — uploading a new resume must not reset it
            for k in BASICS:
                if prev.get(k):
                    data_new[k] = prev[k]
            if prev.get("user_edited") and prev.get("total_experience_years") is not None:
                data_new["total_experience_years"] = prev["total_experience_years"]
        with self.db.transaction():
            first = self.db.scalar("SELECT COUNT(*) FROM resumes") == 0
            rid = self.db.insert("resumes", {
                "label": (label or Path(filename).stem)[:120], "filename": Path(filename).name[:200], "file_hash": fhash,
                "stored_path": str(stored), "mime": kind, "text": text, "parsed_json": dumps(parsed),
                "parse_method": parsed.get("method", "algorithmic"), "is_active": 1 if first else 0, "created_at": now})
            pid = self.db.insert("profiles", {"resume_id": rid, "data_json": dumps(data_new), "version": 1,
                                              "is_active": 0, "created_at": now, "updated_at": now})
        self.activate(pid)  # the newest resume is the one searches use
        return {"resume_id": rid, "profile_id": pid, "duplicate": False, "method": parsed.get("method"), "note": ai_note, "activated": True}

    def active(self) -> dict | None:
        row = self.db.one("SELECT * FROM profiles WHERE is_active = 1 ORDER BY id DESC LIMIT 1")
        if not row:
            return None
        return {**loads(row["data_json"], {}), "_id": row["id"], "_version": row["version"], "_resume_id": row["resume_id"],
                "_updated_at": row["updated_at"]}

    def get(self, pid: int) -> dict | None:
        row = self.db.one("SELECT * FROM profiles WHERE id = ?", (pid,))
        if not row:
            return None
        return {**loads(row["data_json"], {}), "_id": row["id"], "_version": row["version"], "_resume_id": row["resume_id"],
                "_active": bool(row["is_active"]), "_updated_at": row["updated_at"]}

    def list(self) -> list[dict]:
        rows = self.db.all("SELECT p.id, p.version, p.is_active, p.updated_at, p.resume_id, r.label, r.filename, r.parse_method, r.created_at "
                           "FROM profiles p LEFT JOIN resumes r ON r.id = p.resume_id ORDER BY p.id DESC")
        for r in rows:
            d = loads(self.db.scalar("SELECT data_json FROM profiles WHERE id = ?", (r["id"],)), {})
            r["name"] = d.get("name")
            r["headline"] = d.get("headline")
        return rows

    def create_blank(self) -> int:
        now = utcnow()
        with self.db.transaction():
            first = self.db.scalar("SELECT COUNT(*) FROM profiles") == 0
            return self.db.insert("profiles", {"resume_id": None, "data_json": dumps({"skills": [], "target_roles": [], "analysis_method": "manual"}),
                                               "version": 1, "is_active": 1 if first else 0, "created_at": now, "updated_at": now})

    def update(self, pid: int, data: dict) -> dict:
        row = self.db.one("SELECT * FROM profiles WHERE id = ?", (pid,))
        if not row:
            raise KeyError("profile not found")
        cur = loads(row["data_json"], {})
        cur.update(sanitize_profile(data))
        cur["user_edited"] = True
        self.db.update("profiles", pid, {"data_json": dumps(cur), "version": row["version"] + 1, "updated_at": utcnow()})
        return self.get(pid)

    def activate(self, pid: int) -> None:
        with self.db.transaction():
            if not self.db.one("SELECT id FROM profiles WHERE id = ?", (pid,)):
                raise KeyError("profile not found")
            self.db.execute("UPDATE profiles SET is_active = 0")
            self.db.execute("UPDATE profiles SET is_active = 1 WHERE id = ?", (pid,))
            rid = self.db.scalar("SELECT resume_id FROM profiles WHERE id = ?", (pid,))
            self.db.execute("UPDATE resumes SET is_active = CASE WHEN id = ? THEN 1 ELSE 0 END", (rid,))

    def delete_profile(self, pid: int) -> None:
        with self.db.transaction():
            row = self.db.one("SELECT * FROM profiles WHERE id = ?", (pid,))
            if not row:
                return
            self.db.execute("DELETE FROM profiles WHERE id = ?", (pid,))
            if row["is_active"]:
                nxt = self.db.scalar("SELECT id FROM profiles ORDER BY id DESC LIMIT 1")
                if nxt:
                    self.db.execute("UPDATE profiles SET is_active = 1 WHERE id = ?", (nxt,))

    def delete_resume(self, rid: int, delete_profiles: bool = False) -> None:
        row = self.db.one("SELECT * FROM resumes WHERE id = ?", (rid,))
        if not row:
            return
        try:
            Path(row["stored_path"]).unlink(missing_ok=True)
        except OSError as e:
            log.warning("could not delete resume file: %s", e)
        with self.db.transaction():
            if delete_profiles:
                for p in self.db.all("SELECT id FROM profiles WHERE resume_id = ?", (rid,)):
                    self.delete_profile(p["id"])
            self.db.execute("DELETE FROM resumes WHERE id = ?", (rid,))
