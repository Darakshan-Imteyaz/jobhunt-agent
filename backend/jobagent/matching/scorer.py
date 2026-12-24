"""Explainable job ↔ profile match scoring (0–100).

Deterministic and transparent: every component reports its own score, whether the
data was known, and a human-readable explanation. Unknown data is scored neutrally and
flagged — it is never assumed to match, so scores are not inflated.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter

from ..util.fuzz import fuzz

from ..dedup.fingerprint import tokens
from ..dedup.normalize import CITY_COUNTRY, canonical_city, parse_location, title_key
from ..db import loads
from ..nlp.extract import canonical_skill, is_soft_skill, role_family_for_title
from ..nlp.taxonomy import RELATED_FAMILIES, SENIORITY_LEVELS

DEFAULT_WEIGHTS = {
    "skills": 35, "title": 20, "experience": 15, "location": 10, "seniority": 5,
    "employment_type": 5, "salary": 5, "semantic": 5,
}
NEUTRAL = 0.5
EXPERIENCE_TOLERANCE = 1.0  # one year above or below the requirement still counts as a fit

SENIORITY_INDEX = {lvl: i for i, lvl in enumerate(SENIORITY_LEVELS)}


def profile_version(profile: dict, prefs: dict, weights: dict) -> str:
    blob = json.dumps({"p": profile, "s": prefs, "w": weights}, sort_keys=True, default=str)
    return hashlib.sha1(blob.encode()).hexdigest()[:16]


def profile_skills(profile: dict) -> list[str]:
    sk = profile.get("skills") or []
    if isinstance(sk, dict):  # parser format
        sk = (sk.get("technical") or []) + (sk.get("tools") or []) + (sk.get("soft") or [])
    out = []
    for s in sk:
        name = s.get("name") if isinstance(s, dict) else s
        if name:
            out.append(canonical_skill(name))
    return list(dict.fromkeys(out))


def target_roles(profile: dict, prefs: dict | None = None) -> list[str]:
    roles = [r for r in ((prefs or {}).get("roles") or []) if r]
    if not roles:
        for r in profile.get("target_roles") or []:
            if isinstance(r, dict):
                if r.get("enabled", True) and r.get("title"):
                    roles.append(r["title"])
            elif r:
                roles.append(r)
    return roles


def _profile_text(profile: dict) -> str:
    parts = [profile.get("summary") or "", " ".join(profile_skills(profile)), " ".join(target_roles(profile))]
    for e in profile.get("experience") or []:
        parts.append(f"{e.get('title') or ''} {e.get('description') or ''}")
    for p in profile.get("projects") or []:
        parts.append(f"{p.get('name', '')} {p.get('description', '')}")
    return "\n".join(parts)


def _tf(text: str) -> Counter:
    return Counter(tokens(text))


def cosine_tf(a: str, b: str) -> float:
    ta, tb = _tf(a), _tf(b)
    if not ta or not tb:
        return 0.0
    wa = {k: 1 + math.log(v) for k, v in ta.items()}
    wb = {k: 1 + math.log(v) for k, v in tb.items()}
    dot = sum(wa[k] * wb[k] for k in wa.keys() & wb.keys())
    na = math.sqrt(sum(v * v for v in wa.values()))
    nb = math.sqrt(sum(v * v for v in wb.values()))
    return dot / (na * nb) if na and nb else 0.0


def _fmt_years(a, b) -> str:
    if a is None:
        return "not stated"
    if b is None:
        return f"{a:g}+ years"
    return f"{a:g}–{b:g} years"


class Scorer:
    def __init__(self, profile: dict, prefs: dict | None = None, weights: dict | None = None):
        self.profile = profile or {}
        self.prefs = prefs or {}
        self.weights = {**DEFAULT_WEIGHTS, **(weights or {})}
        self.skills = profile_skills(self.profile)
        self.skill_set = {s.lower() for s in self.skills}
        self.roles = target_roles(self.profile, self.prefs)
        self.role_keys = [title_key(r) for r in self.roles]
        self.role_families = {role_family_for_title(r) for r in self.roles} - {None}
        self.years = self.profile.get("total_experience_years")
        self.level = self.profile.get("seniority")
        self.profile_text = _profile_text(self.profile)
        self.version = profile_version(
            {"skills": self.skills, "roles": self.roles, "years": self.years, "level": self.level}, self.prefs, self.weights)

    # ------------------------------------------------------------------------------
    def score(self, job: dict, semantic_override: float | None = None) -> dict:
        comps: list[dict] = []
        strengths: list[str] = []
        concerns: list[str] = []
        caps: list[tuple[int, str]] = []
        skills = loads(job.get("skills_json"), {}) if isinstance(job.get("skills_json"), str) else (job.get("skills") or {})
        required = [s for s in skills.get("required", []) if not is_soft_skill(s)]
        preferred = [s for s in skills.get("preferred", []) if not is_soft_skill(s)]

        # --- skills ---
        matched_req = [s for s in required if s.lower() in self.skill_set]
        missing_req = [s for s in required if s.lower() not in self.skill_set]
        matched_pref = [s for s in preferred if s.lower() in self.skill_set]
        missing_pref = [s for s in preferred if s.lower() not in self.skill_set]
        if required or preferred:
            r = len(matched_req) / len(required) if required else None
            p = len(matched_pref) / len(preferred) if preferred else None
            if r is None:
                s_sk = p
            elif p is None:
                s_sk = r
            else:
                s_sk = 0.8 * r + 0.2 * p
            # very short requirement lists are less reliable; damp towards neutral
            n = len(required) + len(preferred)
            if n < 3:
                s_sk = 0.6 * s_sk + 0.4 * NEUTRAL
            comps.append(self._c("skills", s_sk, True,
                                 f"{len(matched_req)}/{len(required)} required skills" + (f", {len(matched_pref)}/{len(preferred)} preferred" if preferred else "")))
            if matched_req and len(matched_req) >= max(1, len(required) // 2):
                strengths.append(f"Strong skill overlap: {', '.join(matched_req[:6])}")
            if missing_req:
                concerns.append(f"Missing required skills: {', '.join(missing_req[:6])}")
        else:
            comps.append(self._c("skills", NEUTRAL, False, "No recognisable skills listed in the job"))

        # --- title ---
        jt = job.get("title_key") or title_key(job.get("title") or "")
        best = 0.0
        best_role = None
        for role, rk in zip(self.roles, self.role_keys):
            sim = (fuzz.token_set_ratio(jt, rk) * 0.5 + fuzz.token_sort_ratio(jt, rk) * 0.5) / 100
            if sim > best:
                best, best_role = sim, role
        fam = role_family_for_title(job.get("title") or "")
        if fam and fam in self.role_families:
            best = max(best, 0.75)
        elif fam and any(fam in RELATED_FAMILIES.get(f, set()) for f in self.role_families):
            best = max(best, 0.45)
        if self.roles:
            comps.append(self._c("title", best, True, f"closest target role: {best_role}" if best_role else "no close target role"))
            if best >= 0.75:
                strengths.append(f"Title matches your target role{f' “{best_role}”' if best_role else ''}")
            elif best < 0.4:
                concerns.append("Job title is outside your target roles")
        else:
            comps.append(self._c("title", NEUTRAL, False, "No target roles set"))

        # --- experience ---
        jmin, jmax = job.get("experience_min"), job.get("experience_max")
        exp_text = f"Job requires {_fmt_years(jmin, jmax)}. "
        if self.years is None:
            comps.append(self._c("experience", NEUTRAL, False, "Your total experience is unknown"))
            exp_text += "Your experience is not set in your profile."
            gap = None
        elif jmin is None:
            comps.append(self._c("experience", 0.6, False, "Experience requirement not stated"))
            exp_text = f"Experience requirement not stated. You have approximately {self.years:g} years."
            gap = None
        else:
            gap = jmin - self.years
            if gap <= EXPERIENCE_TOLERANCE and (jmax is None or self.years <= jmax + EXPERIENCE_TOLERANCE):
                s_exp = 1.0
                strengths.append(f"Experience fits ({_fmt_years(jmin, jmax)} required{', within 1 year' if gap > 0 or (jmax is not None and self.years > jmax) else ''})")
                gap = max(gap, 0)
            elif gap > 0:
                s_exp = max(0.0, 1 - (gap - EXPERIENCE_TOLERANCE) / 3)
                concerns.append(f"Experience gap of about {gap:g} year(s)")
                if gap >= 3:
                    caps.append((45, "large experience gap"))
            else:
                s_exp = 0.7
                concerns.append("You may be over-qualified for this role")
            comps.append(self._c("experience", s_exp, True, f"you: ~{self.years:g} yrs; job: {_fmt_years(jmin, jmax)}"))
            exp_text += f"You have approximately {self.years:g} years."

        # --- seniority ---
        js = job.get("seniority")
        if js in SENIORITY_INDEX and self.level in SENIORITY_INDEX:
            d = abs(SENIORITY_INDEX[js] - SENIORITY_INDEX[self.level])
            s_sen = 1.0 if d == 0 else 0.6 if d == 1 else 0.2
            comps.append(self._c("seniority", s_sen, True, f"job: {js}; you: {self.level}"))
            if d >= 2:
                concerns.append(f"Seniority mismatch (job is {js}, you are {self.level})")
        else:
            comps.append(self._c("seniority", 0.6, False, "Seniority unknown"))

        # --- location & work mode ---
        s_loc, loc_known, loc_text = self._location(job)
        comps.append(self._c("location", s_loc, loc_known, loc_text))
        if loc_known and s_loc >= 0.9:
            strengths.append(f"Location/work mode fits ({loc_text})")
        elif loc_known and s_loc <= 0.3:
            concerns.append(loc_text)
            caps.append((40, "outside preferred location / work mode"))

        # --- employment type ---
        et = job.get("employment_type")
        wanted = self.prefs.get("employment_types") or []
        if et and wanted:
            ok = et in wanted
            comps.append(self._c("employment_type", 1.0 if ok else 0.0, True, f"{et.replace('_', ' ')}"))
            if not ok:
                concerns.append(f"Employment type is {et.replace('_', ' ')}, not in your preferences")
                caps.append((50, "employment type not preferred"))
        else:
            comps.append(self._c("employment_type", 0.7 if not et else 1.0, bool(et), et.replace("_", " ") if et else "not stated"))

        # --- salary ---
        comps.append(self._salary(job, concerns, strengths))

        # --- semantic ---
        if semantic_override is not None:
            s_sem, how = semantic_override, "embedding similarity"
        else:
            cos = cosine_tf(self.profile_text, f"{job.get('title') or ''}\n{job.get('description') or ''}")
            s_sem, how = min(1.0, cos / 0.35), "keyword (TF) similarity"
        comps.append(self._c("semantic", s_sem, bool(job.get("description")), how))

        total_w = sum(c["weight"] for c in comps)
        raw = sum(c["score"] * c["weight"] for c in comps) / total_w * 100 if total_w else 0
        score = raw
        applied_cap = None
        for cap, why in caps:
            if score > cap:
                score = cap
                applied_cap = why
        known = sum(1 for c in comps if c["known"])
        confidence = round(known / len(comps), 2)

        matched_all = matched_req + matched_pref
        if score >= 75:
            rec = "Strong match — worth applying soon."
        elif score >= 60:
            rec = "Good match — review the gaps before applying."
        elif score >= 45:
            rec = "Partial match — consider if you can close the gaps."
        else:
            rec = "Weak match for your current profile and preferences."
        return {
            "score": round(score),
            "raw_score": round(raw, 1),
            "cap_reason": applied_cap,
            "confidence": confidence,
            "components": comps,
            "matched_skills": matched_all,
            "missing_skills": missing_req,
            "missing_preferred_skills": missing_pref,
            "experience": exp_text.strip(),
            "experience_gap_years": gap if gap and gap > 0 else 0,
            "seniority": comps[3]["detail"],
            "location": loc_text,
            "strengths": strengths,
            "concerns": concerns,
            "recommendation": rec,
            "method": "algorithmic",
            "profile_version": self.version,
        }

    # ------------------------------------------------------------------------------
    def _c(self, key: str, score: float, known: bool, detail: str) -> dict:
        return {"key": key, "score": round(max(0.0, min(1.0, score)), 3), "weight": self.weights.get(key, 0),
                "known": known, "detail": detail}

    def _location(self, job: dict) -> tuple[float, bool, str]:
        prefs = self.prefs.get("locations") or {}
        modes = self.prefs.get("work_modes") or []
        wm = job.get("work_mode")
        loc = parse_location(job.get("location_text"))
        if wm == "remote":
            loc["remote"] = True
        if wm and modes and wm not in modes:
            return 0.2, True, f"Work mode is {wm}, not in your preferences ({', '.join(modes)})"
        if loc.get("remote") and (not modes or "remote" in modes):
            return 1.0, True, "Remote"
        countries = {c.upper() for c in prefs.get("countries") or []}
        cities = {canonical_city(c) for c in prefs.get("cities") or []}
        if prefs.get("worldwide", True) and not countries and not cities:
            if not loc.get("key"):
                return NEUTRAL, False, "Location not stated"
            return 1.0, True, f"{job.get('location_text')} (worldwide search)"
        if not loc.get("key"):
            return NEUTRAL, False, "Location not stated"
        city = (loc.get("city") or "").lower()
        if city and city in cities:
            return 1.0, True, f"{job.get('location_text')} is one of your cities"
        if loc.get("country") and loc["country"] in countries:
            return 0.9 if cities else 1.0, True, f"{job.get('location_text')} is in a preferred country"
        if prefs.get("worldwide"):
            return 0.7, True, f"{job.get('location_text')} (outside preferred places, worldwide allowed)"
        return 0.1, True, f"{job.get('location_text')} is outside your preferred locations"

    def _salary(self, job: dict, concerns: list, strengths: list) -> dict:
        sp = self.prefs.get("salary") or {}
        pmin = sp.get("min")
        jmin, jmax, cur = job.get("salary_min"), job.get("salary_max"), job.get("salary_currency")
        if not pmin or (jmin is None and jmax is None):
            return self._c("salary", NEUTRAL, False, "Salary not stated" if jmin is None and jmax is None else "No salary preference set")
        pcur = (sp.get("currency") or "").upper()
        if cur and pcur and cur.upper() != pcur:
            return self._c("salary", NEUTRAL, False, f"Salary in {cur}, your preference is in {pcur}")
        top = jmax or jmin
        if (job.get("salary_period") or "year") != (sp.get("period") or "year"):
            return self._c("salary", NEUTRAL, False, "Salary period differs from your preference")
        if top >= pmin:
            strengths.append("Salary meets your minimum")
            return self._c("salary", 1.0, True, f"up to {top:,.0f} {cur or ''}".strip())
        concerns.append("Salary below your minimum")
        return self._c("salary", 0.15, True, f"up to {top:,.0f} {cur or ''} < your minimum {pmin:,.0f}")


def passes_filters(job: dict, prefs: dict, my_years: float | None = None) -> tuple[bool, str]:
    """Hard filters from search preferences, used to drop irrelevant feed items before storage.

    ``my_years`` (profile experience) is used when the experience preference is "match my experience".
    """
    title = (job.get("title") or "").lower()
    text = f"{title}\n{(job.get('description') or '')[:3000].lower()}"
    for kw in prefs.get("exclude_keywords") or []:
        if kw and re.search(r"(?<!\w)" + re.escape(kw.lower()) + r"(?!\w)", title):
            return False, f"excluded keyword '{kw}' in title"
    if prefs.get("exclude_internships") and is_internship(job.get("title"), job.get("employment_type")):
        return False, "internship / trainee role (excluded in your profile)"
    wm = job.get("work_mode")
    modes = prefs.get("work_modes") or []
    if wm and modes and wm not in modes:
        return False, f"work mode {wm} not wanted"
    et = job.get("employment_type")
    ets = prefs.get("employment_types") or []
    if et and ets and et not in ets:
        return False, f"employment type {et} not wanted"
    locs = prefs.get("locations") or {}
    countries = {c.upper() for c in locs.get("countries") or []}
    cities = {canonical_city(c) for c in locs.get("cities") or []}
    if (countries or cities) and not locs.get("worldwide"):
        # Strict: only the chosen countries / cities (a chosen city's country counts for remote eligibility only).
        loc = parse_location(job.get("location_text"))
        is_remote = loc.get("remote") or wm == "remote"
        remote_scope = locs.get("remote_scope", "countries")
        home = countries | {CITY_COUNTRY[c] for c in cities if c in CITY_COUNTRY}
        if is_remote:  # remote jobs follow the remote setting: none / open to my countries / anywhere
            if remote_scope == "none":
                return False, "remote job (you chose not to see remote jobs)"
            if remote_scope == "countries" and loc.get("country") and loc["country"] not in home:
                return False, f"remote, but only for {loc['country']}"
        elif loc.get("country") and loc["country"] in countries:
            pass
        elif loc.get("city") and loc["city"] in cities:
            pass
        elif not loc.get("key"):
            if not prefs.get("include_unknown_location"):
                return False, "location not stated"
        else:
            return False, f"outside your region ({job.get('location_text') or 'unknown'})"
    exp = prefs.get("experience") or {}
    jmin = job.get("experience_min")
    if exp.get("preset") == "mine" and my_years is not None:
        if jmin is not None and jmin > my_years + EXPERIENCE_TOLERANCE:
            return False, f"requires {jmin:g}+ years (you have ~{my_years:g}; ±1 year allowed)"
        if job.get("experience_max") is not None and job["experience_max"] < my_years - EXPERIENCE_TOLERANCE:
            return False, "below your experience level (±1 year allowed)"
    elif exp.get("max") is not None and jmin is not None and jmin > float(exp["max"]) + 1:
        return False, f"requires {jmin:g}+ years"
    if exp.get("min") is not None and job.get("experience_max") is not None and job["experience_max"] < float(exp["min"]) - 1:
        return False, "too junior for your range"
    sal = prefs.get("salary") or {}
    if sal.get("min") and not sal.get("include_unknown", True) and job.get("salary_min") is None and job.get("salary_max") is None:
        return False, "salary not stated"
    if prefs.get("visa_sponsorship") and job.get("visa_sponsorship") == "no":
        return False, "no visa sponsorship"
    req_kw = [k for k in prefs.get("keywords") or [] if k]
    if req_kw and not any(re.search(r"(?<!\w)" + re.escape(k.lower()) + r"(?!\w)", text) for k in req_kw):
        return False, "required keywords not present"
    return True, ""


# Words that don't change *what* the job is.
_TITLE_IGNORE = {"senior", "junior", "lead", "principal", "staff", "mid", "level", "entry", "graduate", "head", "chief", "i", "ii", "iii",
                 "iv", "v", "1", "2", "3", "4", "associate", "trainee", "intern", "experienced", "expert", "specialised", "specialized",
                 "and", "the", "of", "for", "in", "with", "at", "a", "an", "to", "remote", "hybrid", "onsite", "m", "f", "d", "w", "x", "role"}
# Interchangeable words inside a job title (same job, different wording).
_TITLE_SYNONYMS = [
    {"developer", "engineer", "programmer", "dev", "coder"},
    {"frontend", "ui", "react", "angular", "vue", "web"},
    {"backend", "server", "api"},
    {"fullstack", "mern", "mean"},
    {"executive", "specialist", "generalist", "officer", "coordinator"},
    {"manager", "mgr"},
    {"hr", "humanresources", "people", "talent"},
    {"recruiter", "recruitment", "acquisition", "sourcer"},
    {"analyst", "analytics"},
    {"designer", "design"},
    {"marketing", "marketer", "growth"},
    {"qa", "quality", "test", "tester", "testing", "sdet"},
    {"devops", "sre", "reliability", "platform"},
    {"ml", "machine", "ai"},
    {"sales", "bdm", "bde", "businessdevelopment"},
    {"support", "service", "helpdesk"},
    {"accountant", "accounts", "accounting"},
]
_SYN_INDEX = {w: i for i, group in enumerate(_TITLE_SYNONYMS) for w in group}
_PHRASES = [(r"\bfull[\s-]*stack\b", "fullstack"), (r"\bhuman resources?\b", "humanresources"), (r"\bbusiness development\b", "businessdevelopment"),
            (r"\bmachine learning\b", "ml"), (r"\bsoftware development engineer\b", "software developer"),
            (r"\b(sde|swe)\b", "software developer"), (r"\bui\s*/\s*ux\b", "uiux")]


def _title_groups(title: str) -> set:
    t = title_key(title)
    for rx, rep_ in _PHRASES:
        t = re.sub(rx, rep_, t)
    out = set()
    for w in re.split(r"[\s/,&+-]+", t):
        if w and w not in _TITLE_IGNORE:
            out.add(_SYN_INDEX.get(w, w))
    return out


def title_matches(job_title: str, roles: list[str]) -> str | None:
    """Return the target role a job title belongs to, or None.

    Strict by design: every meaningful word of one of the user's titles must appear in the job title
    (interchangeable words like developer/engineer count as the same word). Seniority words are ignored.
    """
    jg = _title_groups(job_title or "")
    if not jg:
        return None
    jk = title_key(job_title or "")
    for r in roles:
        rg = _title_groups(r)
        if rg and rg <= jg:
            return r
        if fuzz.token_set_ratio(jk, title_key(r)) >= 92:  # spelling variants
            return r
    return None


def title_relevant(title: str, roles: list[str], extra_keywords: list[str] | None = None) -> bool:
    """Relevance gate used by connectors before storing anything (title-first, see ``title_matches``)."""
    if not roles:
        return True
    if title_matches(title, roles):
        return True
    tk = title_key(title)
    return any(kw and kw.lower() in tk for kw in extra_keywords or [])


_INTERNSHIP = re.compile(
    r"\b(intern|interns|internship|internships|trainee|trainees|apprentice|apprentices|apprenticeship|co-?op|"
    r"werkstudent\w*|working student|praktikant\w*|praktikum|stagiaire|summer analyst|summer associate|"
    r"graduate trainee|industrial training|student job|student assistant)\b", re.I)


def is_internship(title: str | None, employment_type: str | None = None) -> bool:
    if employment_type == "internship":
        return True
    t = title or ""
    if re.search(r"\binternal\b|\binternational\b", t, re.I) and not re.search(r"\bintern(ship)?s?\b", t, re.I):
        return False
    return bool(_INTERNSHIP.search(t))


def profile_match(job: dict, prefs: dict, my_years: float | None) -> tuple[bool, str]:
    """Does a job belong in the user's results? (title, region, experience, exclusions)"""
    roles = prefs.get("roles") or []
    if roles and not title_matches(job.get("title") or "", roles):
        return False, "title is not one of your job titles"
    return passes_filters(job, prefs, my_years)
