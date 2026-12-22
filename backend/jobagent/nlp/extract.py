"""Deterministic information extraction used for jobs and resumes."""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from .taxonomy import (
    CASE_SENSITIVE_ALIASES,
    ROLES,
    SOFT_SKILL_CATEGORIES,
    WEAK_ALIASES,
    all_skills,
)

# ---------------------------------------------------------------------------- skills

_SPECIAL = {
    # Ambiguous single words need list/sentence context.
    "Go": r"(?:(?<=[,/(|])\s?Go(?=\s?[,/)|])|\bGo(?=\s(?:developer|programming|engineer|language|lang)\b)|(?<=\bin\s)Go\b|\bGolang\b)",
    "C": r"(?:(?<=[,/(|])\s?C(?=\s?[,/)|])|\bC(?=\s(?:programming|language|developer)\b)|(?<=\bin\s)C\b(?![+#\-&']))",
    "R": r"(?:(?<=[,/(|])\s?R(?=\s?[,/)|])|\bR(?=\s(?:programming|language|studio)\b)|(?<=\bin\s)R\b(?![&\-']))",
}


@dataclass(frozen=True)
class _SkillPattern:
    canonical: str
    category: str
    regex: re.Pattern
    weak: bool


@lru_cache(maxsize=1)
def _skill_patterns() -> tuple[_SkillPattern, ...]:
    pats: list[_SkillPattern] = []
    for canon, (cat, aliases) in all_skills().items():
        for alias in aliases:
            if alias in _SPECIAL and alias in CASE_SENSITIVE_ALIASES:
                rx = re.compile(_SPECIAL[alias])
            elif alias in CASE_SENSITIVE_ALIASES:
                rx = re.compile(r"(?<![\w+#.])" + re.escape(alias) + r"(?![\w+#&\-'])")
            else:
                rx = re.compile(r"(?<![\w+#])" + re.escape(alias) + r"(?![\w+#])", re.IGNORECASE)
            pats.append(_SkillPattern(canon, cat, rx, alias.lower() in WEAK_ALIASES))
    return tuple(pats)


def skill_category(canonical: str) -> str | None:
    entry = all_skills().get(canonical)
    return entry[0] if entry else None


def canonical_skill(name: str) -> str:
    """Map a user-entered skill to its canonical spelling when known."""
    n = name.strip()
    low = n.lower()
    for canon, (_cat, aliases) in all_skills().items():
        if low == canon.lower() or low in (a.lower() for a in aliases):
            return canon
    return n


def extract_skills(text: str, allow_weak: bool = False, extra: list[str] | None = None) -> list[str]:
    """Return canonical skills found in text, ordered by first occurrence."""
    if not text:
        return []
    found: dict[str, int] = {}
    weak_hits: dict[str, int] = {}
    for p in _skill_patterns():
        m = p.regex.search(text)
        if not m:
            continue
        if p.weak and not allow_weak:
            weak_hits[p.canonical] = min(weak_hits.get(p.canonical, 1 << 30), m.start())
            continue
        found[p.canonical] = min(found.get(p.canonical, 1 << 30), m.start())
    for extra_skill in extra or []:
        es = extra_skill.strip()
        if not es or es in found:
            continue
        m = re.search(r"(?<![\w+#])" + re.escape(es) + r"(?![\w+#])", text, re.IGNORECASE)
        if m:
            found[es] = m.start()
    return [k for k, _ in sorted(found.items(), key=lambda kv: kv[1])]


def is_soft_skill(skill: str) -> bool:
    return skill_category(skill) in SOFT_SKILL_CATEGORIES


# ----------------------------------------------------------------------- sections

_HEADER_HINTS = {
    "requirements": ["requirement", "qualification", "what you'll need", "what you will need", "what we're looking for",
                     "what we are looking for", "must have", "must-have", "you have", "about you", "who you are",
                     "skills", "your profile", "your background", "what you bring", "experience required", "eligibility"],
    "preferred": ["nice to have", "nice-to-have", "preferred", "bonus", "good to have", "desirable", "plus if", "would be a plus",
                  "extra credit", "it's a plus", "pluses"],
    "responsibilities": ["responsibilit", "what you'll do", "what you will do", "the role", "your role", "duties",
                         "your impact", "day to day", "day-to-day", "what you’ll do", "in this role", "key tasks"],
    "benefits": ["benefit", "perks", "what we offer", "we offer", "compensation"],
    "about": ["about us", "about the company", "who we are", "company overview", "about the team"],
}


def _header_kind(line: str) -> str | None:
    s = line.strip().strip("#*•-:").strip().lower()
    if not s or len(s) > 70:
        return None
    if len(s.split()) > 9:
        return None
    for kind in ("preferred", "requirements", "responsibilities", "benefits", "about"):
        if any(h in s for h in _HEADER_HINTS[kind]):
            return kind
    return None


def split_sections(text: str) -> dict[str, str]:
    """Split a job description into coarse sections. Unknown content goes to 'body'."""
    sections: dict[str, list[str]] = {"body": []}
    current = "body"
    for line in (text or "").splitlines():
        kind = _header_kind(line) if (line.strip().endswith(":") or len(line.strip()) < 60) else None
        if kind:
            current = kind
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items() if "".join(v).strip()}


def job_skill_breakdown(text: str, extra: list[str] | None = None) -> dict[str, list[str]]:
    """Required vs preferred skills. If no 'preferred' section exists everything is 'required'."""
    secs = split_sections(text)
    preferred = extract_skills(secs.get("preferred", ""), extra=extra)
    all_found = extract_skills(text, extra=extra)
    required = [s for s in all_found if s not in preferred]
    # Preferred-only skills that also appear in requirements stay required.
    req_text = "\n".join(secs.get(k, "") for k in ("requirements", "responsibilities", "body"))
    req_skills = set(extract_skills(req_text, extra=extra))
    preferred = [s for s in preferred if s not in req_skills]
    required = [s for s in all_found if s not in preferred]
    return {"required": required, "preferred": preferred}


# --------------------------------------------------------------------- experience

_NUM = r"(\d{1,2}(?:\.\d)?)"
_YRS = r"\s*(?:\+\s*)?(?:years?|yrs?|yoe)\b"
_RANGE_RE = re.compile(_NUM + r"\s*(?:\+)?\s*(?:-|–|—|to)\s*" + _NUM + _YRS, re.I)
_MIN_RE = re.compile(r"(?:minimum|min\.?|at least|over|more than)?\s*(?:of\s*)?" + _NUM + r"\s*\+?" + _YRS, re.I)
_FRESHER_RE = re.compile(r"\b(fresher|freshers|fresh graduates?|no experience required|entry[- ]level|new grad(?:uate)?s?)\b", re.I)


def extract_experience(text: str) -> tuple[float | None, float | None]:
    """Years of experience required (min, max). Looks near the word 'experience' first."""
    if not text:
        return None, None
    candidates: list[tuple[float, float | None, int]] = []
    for m in _RANGE_RE.finditer(text):
        a, b = float(m.group(1)), float(m.group(2))
        if a <= b <= 30:
            candidates.append((a, b, m.start()))
    for m in _MIN_RE.finditer(text):
        a = float(m.group(1))
        after = text[m.end(): m.end() + 12].lower()
        if re.match(r"\s*(ago|old|in business|of history)", after):
            continue  # "founded 10 years ago" is not a requirement
        if a <= 25 and not any(c[2] <= m.start() <= c[2] + 15 for c in candidates):
            candidates.append((a, None, m.start()))
    if candidates:
        def near_exp(c):
            window = text[max(0, c[2] - 60): c[2] + 60].lower()
            return 0 if "experience" in window or "exp" in window else 1
        candidates.sort(key=lambda c: (near_exp(c), c[1] is None, c[2]))
        best = candidates[0]
        return best[0], best[1]
    if _FRESHER_RE.search(text):
        return 0.0, 1.0
    return None, None


# --------------------------------------------------------------------- work mode etc.

def detect_work_mode(title: str = "", location: str = "", description: str = "") -> str | None:
    tl = f"{title} {location}".lower()
    if "hybrid" in tl:
        return "hybrid"
    if re.search(r"\b(remote|work from home|wfh|anywhere|distributed)\b", tl):
        return "remote"
    if re.search(r"\b(on-?site|in[- ]office|work from office|wfo)\b", tl):
        return "onsite"
    d = (description or "").lower()
    if re.search(r"\bhybrid (role|position|work|model|working)\b|\bhybrid\b.{0,30}\b(office|days)\b", d):
        return "hybrid"
    if re.search(r"\b(fully remote|100% remote|remote[- ]first|this (is a|role is) remote|remote position|remote role|work from anywhere)\b", d):
        return "remote"
    if re.search(r"\b(on-?site (role|position)|work from office|5 days (a week )?in (the )?office|in-office)\b", d):
        return "onsite"
    return None


_EMP_PATTERNS = [
    ("internship", r"\b(intern|internship|trainee|apprentice(ship)?)\b"),
    ("freelance", r"\b(freelance|freelancer|gig)\b"),
    ("contract", r"\b(contract|contractor|fixed[- ]term|c2h|contract[- ]to[- ]hire)\b"),
    ("temporary", r"\b(temporary|temp|seasonal)\b"),
    ("part_time", r"\b(part[- ]time)\b"),
    ("full_time", r"\b(full[- ]time|permanent|fulltime)\b"),
]


def normalize_employment_type(value: str | None) -> str | None:
    if not value:
        return None
    v = value.lower()
    for key, pat in _EMP_PATTERNS:
        if re.search(pat, v):
            return key
    return None


def detect_employment_type(title: str = "", description: str = "", hint: str | None = None) -> str | None:
    if hint:
        n = normalize_employment_type(hint)
        if n:
            return n
    n = normalize_employment_type(title)
    if n:
        return n
    head = (description or "")[:1500].lower()
    for key, pat in _EMP_PATTERNS:
        if key in ("temporary", "freelance"):
            continue
        if re.search(pat, head):
            return key
    return None


def detect_seniority(title: str, exp_min: float | None = None) -> str | None:
    t = (title or "").lower()
    rules = [
        ("internship", r"\b(intern|internship|trainee|apprentice)\b"),
        ("executive", r"\b(chief|cto|ceo|cfo|coo|cmo|vp|vice president|svp|evp)\b"),
        ("director", r"\b(director|head of)\b"),
        ("lead", r"\b(lead|principal|staff|architect)\b"),
        ("manager", r"\b(manager|mgr)\b"),
        ("senior", r"\b(senior|sr\.?|iii|iv)\b"),
        ("junior", r"\b(junior|jr\.?|associate|graduate|fresher|entry[- ]level|trainee|i)\b"),
        ("mid", r"\b(mid[- ]level|intermediate|ii)\b"),
    ]
    for level, pat in rules:
        if re.search(pat, t):
            # "Product Manager"/"Project Manager"/"Account Manager" are role names, not people managers.
            if level == "manager" and re.search(r"\b(product|project|program|account|marketing|community|success|sales|operations|office|hr) manager\b", t):
                break
            return level
    if exp_min is not None:
        if exp_min < 1:
            return "entry"
        if exp_min < 3:
            return "junior"
        if exp_min < 6:
            return "mid"
        return "senior"
    return None


def seniority_from_years(years: float | None) -> str | None:
    if years is None:
        return None
    if years < 1:
        return "entry"
    if years < 3:
        return "junior"
    if years < 6:
        return "mid"
    if years < 10:
        return "senior"
    return "lead"


# --------------------------------------------------------------------------- salary

_CUR_MAP = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "usd": "USD", "eur": "EUR", "gbp": "GBP", "inr": "INR",
            "cad": "CAD", "aud": "AUD", "aed": "AED", "sgd": "SGD", "chf": "CHF", "rs": "INR", "rs.": "INR"}
_SAL_RE = re.compile(
    r"(?P<cur>[$€£₹]|\b(?:USD|EUR|GBP|INR|CAD|AUD|AED|SGD|CHF|Rs\.?)\s?)?"
    r"(?P<a>\d[\d,]*(?:\.\d+)?)\s?(?P<au>k|K|L|lakhs?|LPA|lpa|cr|crore)?"
    r"\s*(?:-|–|—|to)\s*"
    r"(?P<cur2>[$€£₹]|\b(?:USD|EUR|GBP|INR|CAD|AUD|AED|SGD|CHF|Rs\.?)\s?)?"
    r"(?P<b>\d[\d,]*(?:\.\d+)?)\s?(?P<bu>k|K|L|lakhs?|LPA|lpa|cr|crore)?"
    r"\s*(?P<per>per\s+(?:year|annum|month|hour|day)|/\s?(?:yr|year|mo|month|hr|hour|day)|p\.?a\.?|annually|monthly|hourly|LPA)?",
)


def _unit_mult(u: str | None) -> float:
    if not u:
        return 1
    u = u.lower()
    if u == "k":
        return 1_000
    if u in ("l", "lakh", "lakhs", "lpa"):
        return 100_000
    if u in ("cr", "crore"):
        return 10_000_000
    return 1


def extract_salary(text: str) -> dict | None:
    """Only returns a salary when a currency or salary unit makes it unambiguous."""
    if not text:
        return None
    for m in _SAL_RE.finditer(text):
        cur = (m.group("cur") or m.group("cur2") or "").strip().lower()
        unit = m.group("au") or m.group("bu")
        per = (m.group("per") or "").lower()
        if not cur and not unit:
            continue
        try:
            a = float(m.group("a").replace(",", "")) * _unit_mult(m.group("au") or m.group("bu"))
            b = float(m.group("b").replace(",", "")) * _unit_mult(m.group("bu") or m.group("au"))
        except ValueError:
            continue
        if a <= 0 or b < a or b > a * 10:
            continue
        currency = _CUR_MAP.get(cur.rstrip(), None)
        if not currency and unit and unit.lower() in ("l", "lakh", "lakhs", "lpa", "cr", "crore"):
            currency = "INR"
        period = None
        if "hour" in per or "hr" in per:
            period = "hour"
        elif "month" in per or "/mo" in per:
            period = "month"
        elif "day" in per:
            period = "day"
        elif per or (unit and unit.lower() in ("k", "lpa", "l", "lakh", "lakhs")):
            period = "year"
        return {"min": a, "max": b, "currency": currency, "period": period, "text": m.group(0).strip()}
    return None


# ----------------------------------------------------------------------- identifiers

_REQ_RE = re.compile(
    r"\b(?:req(?:uisition)?|job|posting|vacancy|position|reference|ref)\s*(?:id|no\.?|number|#|code)\s*[:#]?\s*([A-Z0-9][A-Z0-9_\-/]{2,24})",
    re.I,
)
_REQ_INLINE = re.compile(r"\b(R-?\d{4,8}|JR-?\d{4,8}|REQ-?\d{3,8})\b")


def extract_requisition_id(text: str) -> str | None:
    if not text:
        return None
    m = _REQ_RE.search(text)
    if m and any(ch.isdigit() for ch in m.group(1)):
        return m.group(1).upper().strip("-/")
    m = _REQ_INLINE.search(text)
    return m.group(1).upper() if m else None


EMAIL_RE = re.compile(r"(?<![\w.+-])([A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]+\.[A-Za-z]{2,24})(?![\w-])")
PHONE_RE = re.compile(r"(?<!\w)(\+?\d[\d\s().-]{8,17}\d)(?!\w)")
URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.I)


def extract_emails(text: str) -> list[str]:
    out: list[str] = []
    for m in EMAIL_RE.finditer(text or ""):
        e = m.group(1).strip(".").lower()
        if e.endswith((".png", ".jpg", ".gif", ".svg", ".webp")) or "example." in e:
            continue
        if e not in out:
            out.append(e)
    return out


def extract_phones(text: str) -> list[str]:
    out = []
    for m in PHONE_RE.finditer(text or ""):
        digits = re.sub(r"\D", "", m.group(1))
        if 10 <= len(digits) <= 15 and not re.fullmatch(r"(19|20)\d{2}\s*[-–]\s*(19|20)\d{2}", m.group(1).strip()):
            if m.group(1).strip() not in out:
                out.append(m.group(1).strip())
    return out


# ------------------------------------------------------------------------- roles

_GENERIC_ROLE_WORDS = {"developer", "engineer", "programmer"}


def role_family_for_title(title: str) -> str | None:
    t = (title or "").lower()
    best: tuple[int, str] | None = None
    for role in ROLES:
        for kw in role["keywords"]:
            if re.search(r"(?<![\w])" + re.escape(kw) + r"(?![\w])", t):
                # generic words only decide the family when nothing more specific matches
                score = 1 if kw in _GENERIC_ROLE_WORDS else len(kw)
                if best is None or score > best[0]:
                    best = (score, role["family"])
    return best[1] if best else None
