"""SQL filters for job lists: alias-aware location and experience matching."""
from __future__ import annotations

import re

from ..dedup.normalize import CITY_COUNTRY, canonical_city, city_variants, country_code, country_names

# When a listing doesn't state years, its seniority (from title/description) gives an approximate range.
_SEN_MIN = ("CASE j.seniority WHEN 'internship' THEN 0 WHEN 'entry' THEN 0 WHEN 'junior' THEN 0 WHEN 'mid' THEN 2 "
            "WHEN 'senior' THEN 5 WHEN 'manager' THEN 5 WHEN 'lead' THEN 7 WHEN 'director' THEN 10 WHEN 'executive' THEN 12 END")
_SEN_MAX = "CASE j.seniority WHEN 'internship' THEN 1 WHEN 'entry' THEN 1 WHEN 'junior' THEN 3 WHEN 'mid' THEN 6 END"
EXP_MIN = f"COALESCE(j.experience_min, {_SEN_MIN})"
EXP_MAX = f"(CASE WHEN j.experience_min IS NOT NULL THEN j.experience_max ELSE {_SEN_MAX} END)"

EXPERIENCE_PRESETS = {
    "internship": (0, 0.5), "fresher": (0, 1), "0-1": (0, 1), "1-2": (1, 2), "2-3": (2, 3), "3-5": (3, 5),
    "5-8": (5, 8), "8+": (8, None),
}
MY_EXPERIENCE_TOLERANCE = 1.0  # one year above or below your experience still counts


def location_clause(text: str | None) -> tuple[str, list]:
    """'Bengaluru, Pune, Germany, remote' -> SQL matching any of them (spelling variants included)."""
    terms = [t.strip() for t in re.split(r"[,;/|]+", text or "") if t.strip()]
    ors: list[str] = []
    params: list = []
    for term in terms:
        low = term.lower()
        if low in ("remote", "wfh", "work from home", "anywhere"):
            ors.append("(j.work_mode = 'remote' OR lower(j.location_text) LIKE '%remote%')")
            continue
        code = country_code(term)
        city = canonical_city(term)
        if code and city not in CITY_COUNTRY:
            names = country_names(code)
            likes = " OR ".join("lower(j.location_text) LIKE ?" for _ in names)
            ors.append(f"(j.country = ?{' OR ' + likes if likes else ''})")
            params += [code, *[f"%{n}%" for n in names]]
            continue
        variants = sorted(city_variants(term))
        if not variants:
            continue
        cond = [f"j.city IN ({','.join('?' for _ in variants)})"]
        params += variants
        for v in variants:
            if len(v) >= 3:
                cond.append("lower(j.location_text) LIKE ?")
                params.append(f"%{v}%")
        ors.append("(" + " OR ".join(cond) + ")")
    if not ors:
        return "", []
    return "(" + " OR ".join(ors) + ")", params


def parse_experience(spec: str | None, my_years: float | None) -> tuple[float, float | None] | None:
    """'mine' | preset ('1-2', '8+', 'fresher') | custom 'a-b' -> (lo, hi)."""
    if not spec:
        return None
    if spec == "mine":
        if my_years is None:
            return None
        return max(0.0, my_years - MY_EXPERIENCE_TOLERANCE), my_years + MY_EXPERIENCE_TOLERANCE
    if spec in EXPERIENCE_PRESETS:
        return EXPERIENCE_PRESETS[spec]
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)?\s*", spec)
    if m:
        return float(m.group(1)), float(m.group(2)) if m.group(2) else None
    return None


def experience_clause(spec: str | None, my_years: float | None, include_unknown: bool = True) -> tuple[str, list]:
    """Job requirement range must overlap the wanted range [lo, hi]."""
    rng = parse_experience(spec, my_years)
    if not rng:
        return "", []
    lo, hi = rng
    if spec == "mine":
        # requirement may not exceed my experience; upper bound may not be far below it (over-qualified)
        cond = f"({EXP_MIN} <= ? AND ({EXP_MAX} IS NULL OR {EXP_MAX} >= ?))"
        params: list = [hi, lo]
    else:
        cond = f"(({EXP_MAX} IS NULL OR {EXP_MAX} >= ?)" + (f" AND {EXP_MIN} <= ?)" if hi is not None else ")")
        params = [lo] + ([hi] if hi is not None else [])
    if include_unknown:
        cond = f"({cond} OR {EXP_MIN} IS NULL)"
    return cond, params
