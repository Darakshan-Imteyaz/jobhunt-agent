"""Saved search configurations (preferences)."""
from __future__ import annotations

from ..db import Database, dumps, loads, utcnow
from ..dedup.normalize import canonical_city

EXPERIENCE_PRESETS = {
    "internship": (0, 0.5), "fresher": (0, 1), "0-1": (0, 1), "1-2": (1, 2), "2-3": (2, 3), "3-5": (3, 5),
    "5-8": (5, 8), "8+": (8, None),
}

DEFAULT_PREFS = {
    "roles": [],                    # empty = use profile target roles
    "keywords": [],
    "exclude_keywords": [],
    "locations": {"worldwide": True, "countries": [], "cities": [], "remote_scope": "worldwide"},
    "work_modes": [],               # empty = any
    "employment_types": [],         # empty = any
    "experience": {"preset": None, "min": None, "max": None},
    "salary": {"min": None, "max": None, "currency": None, "period": "year", "include_unknown": True},
    "posted_within_days": 30,
    "company_sizes": [],
    "industries": [],
    "seniority": [],
    "visa_sponsorship": False,
    "skills": [],
    "categories": [],
    "min_match_score": 0,
}


def normalize_prefs(p: dict | None) -> dict:
    p = p or {}
    out = {**DEFAULT_PREFS, **{k: v for k, v in p.items() if k in DEFAULT_PREFS}}
    out["locations"] = {**DEFAULT_PREFS["locations"], **(p.get("locations") or {})}
    out["salary"] = {**DEFAULT_PREFS["salary"], **(p.get("salary") or {})}
    exp = {**DEFAULT_PREFS["experience"], **(p.get("experience") or {})}
    if exp.get("preset") in EXPERIENCE_PRESETS and exp.get("min") is None and exp.get("max") is None:
        exp["min"], exp["max"] = EXPERIENCE_PRESETS[exp["preset"]]
    out["experience"] = exp
    for k in ("roles", "keywords", "exclude_keywords", "work_modes", "employment_types", "company_sizes", "industries",
              "seniority", "skills", "categories"):
        out[k] = [str(x).strip() for x in out.get(k) or [] if str(x).strip()][:50]
    out["locations"]["countries"] = [c.upper()[:2] for c in out["locations"].get("countries") or [] if c]
    # canonical spelling so "Bengaluru" matches jobs listed as "Bangalore" (and Gurugram/Gurgaon etc.)
    out["locations"]["cities"] = list(dict.fromkeys(canonical_city(c) for c in out["locations"].get("cities") or [] if c and c.strip()))
    if out["locations"]["countries"] or out["locations"]["cities"]:
        out["locations"]["worldwide"] = bool((p.get("locations") or {}).get("worldwide", False))
    return out


def ensure_default(db: Database) -> int:
    row = db.one("SELECT id FROM search_profiles WHERE is_default = 1")
    if row:
        return row["id"]
    row = db.one("SELECT id FROM search_profiles ORDER BY id LIMIT 1")
    if row:
        db.update("search_profiles", row["id"], {"is_default": 1})
        return row["id"]
    now = utcnow()
    return db.insert("search_profiles", {"name": "Default search", "prefs_json": dumps(DEFAULT_PREFS), "schedule_minutes": 360,
                                         "enabled": 1, "is_default": 1, "created_at": now, "updated_at": now})


def get(db: Database, sid: int | None = None) -> dict:
    sid = sid or ensure_default(db)
    row = db.one("SELECT * FROM search_profiles WHERE id = ?", (sid,))
    if not row:
        raise KeyError("search profile not found")
    row["prefs"] = normalize_prefs(loads(row.pop("prefs_json"), {}))
    return row


def list_all(db: Database) -> list[dict]:
    ensure_default(db)
    out = []
    for r in db.all("SELECT * FROM search_profiles ORDER BY is_default DESC, id"):
        r["prefs"] = normalize_prefs(loads(r.pop("prefs_json"), {}))
        out.append(r)
    return out


def save(db: Database, data: dict, sid: int | None = None) -> dict:
    now = utcnow()
    prefs = normalize_prefs(data.get("prefs"))
    sched = int(data.get("schedule_minutes") or 0)
    if sched and sched < 30:
        sched = 30
    vals = {"name": (data.get("name") or "Search")[:80], "prefs_json": dumps(prefs), "schedule_minutes": sched,
            "enabled": 1 if data.get("enabled", True) else 0, "updated_at": now}
    with db.transaction():
        if data.get("is_default"):
            db.execute("UPDATE search_profiles SET is_default = 0")
            vals["is_default"] = 1
        if sid:
            db.update("search_profiles", sid, vals)
        else:
            vals["created_at"] = now
            sid = db.insert("search_profiles", vals)
    ensure_default(db)
    return get(db, sid)


def delete(db: Database, sid: int) -> None:
    with db.transaction():
        row = db.one("SELECT is_default FROM search_profiles WHERE id = ?", (sid,))
        db.execute("DELETE FROM search_profiles WHERE id = ?", (sid,))
    if row and row["is_default"]:
        ensure_default(db)
