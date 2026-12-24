"""Deterministic resume parser -> structured professional profile.

Works fully offline without any AI model. When a local LLM is configured, ``ai.enrich``
may refine the result, but this parser is always the baseline (and the fallback).
"""
from __future__ import annotations

import re
from datetime import date

from ..nlp.extract import (
    canonical_skill,
    EMAIL_RE,
    URL_RE,
    extract_phones,
    extract_skills,
    is_soft_skill,
    role_family_for_title,
    seniority_from_years,
    skill_category,
)
from ..nlp.taxonomy import ROLES

SECTION_HEADERS = {
    "summary": ["summary", "professional summary", "profile", "about me", "objective", "career objective", "professional profile", "overview"],
    "experience": ["experience", "work experience", "professional experience", "employment history", "work history", "employment", "career history", "internships", "internship", "relevant experience"],
    "education": ["education", "academic background", "academics", "educational qualifications", "qualifications", "academic qualifications"],
    "skills": ["skills", "technical skills", "core competencies", "key skills", "competencies", "technologies", "tech stack", "tools", "skills & tools",
               "areas of expertise", "expertise", "skill set", "it skills", "skills and tools", "tools and technologies", "tools & technologies",
               "technical expertise", "technical proficiencies", "technical proficiency", "programming languages", "languages and frameworks",
               "frameworks", "software", "software skills", "core skills", "key competencies", "professional skills", "computer skills",
               "skills summary", "skills & abilities", "skills and abilities", "technical stack", "tech skills", "relevant skills", "skills highlights",
               "functional skills", "domain skills", "skills & expertise", "skills and expertise", "hard skills", "soft skills"],
    "projects": ["projects", "personal projects", "academic projects", "key projects", "selected projects"],
    "certifications": ["certifications", "certificates", "licenses", "licenses & certifications", "courses", "training", "certifications & training"],
    "achievements": ["achievements", "awards", "honors", "honours", "accomplishments", "awards & achievements"],
    "languages": ["languages", "language proficiency"],
    "interests": ["interests", "hobbies"],
}

_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_DATE = rf"(?:{_MON}\.?\s*,?\s*(\d{{4}})|(\d{{1,2}})\s*[/.-]\s*(\d{{4}})|(\d{{4}}))"
_RANGE = re.compile(rf"{_DATE}\s*(?:-|–|—|to|till|until)\s*(?:{_DATE}|(present|current|now|till date|today|ongoing))", re.I)

TITLE_WORDS = re.compile(
    r"\b(engineer|developer|analyst|manager|designer|executive|intern|associate|consultant|specialist|coordinator|lead|officer|"
    r"administrator|architect|scientist|tester|recruiter|writer|marketer|programmer|head|director|trainee|assistant|representative|"
    r"strategist|researcher|accountant|advisor|owner|founder|partner|sde|qa|devops)\b", re.I)
DEGREE_RE = re.compile(
    r"\b(b\.?\s?tech|b\.?\s?e\b|m\.?\s?tech|m\.?\s?e\b|bachelor|master|mba|pgdm|b\.?\s?sc|m\.?\s?sc|bca|mca|ph\.?\s?d|doctorate|diploma|b\.?\s?com|m\.?\s?com|bba|b\.?\s?a\b|m\.?\s?a\b|"
    r"associate degree|high school|hsc|ssc|12th|10th|a-levels|b\.?\s?des|m\.?\s?des|llb|b\.?\s?arch|b\.?\s?pharm)\b", re.I)
INDUSTRIES = {
    "FinTech": ["fintech", "payments", "lending", "neobank"], "Banking & Finance": ["bank", "banking", "financial services", "investment"],
    "Insurance": ["insurance", "insurtech"], "Healthcare": ["healthcare", "hospital", "clinical", "healthtech", "medical"],
    "Pharma & Life sciences": ["pharma", "pharmaceutical", "biotech", "life sciences"], "E-commerce": ["e-commerce", "ecommerce", "marketplace", "online retail"],
    "Retail": ["retail"], "EdTech & Education": ["edtech", "education", "university", "school", "e-learning"], "SaaS": ["saas", "b2b software"],
    "IT Services & Consulting": ["it services", "consulting", "outsourcing", "infosys", "tcs", "wipro", "accenture", "cognizant", "capgemini"],
    "Logistics & Supply chain": ["logistics", "supply chain", "shipping", "warehouse"], "Manufacturing": ["manufacturing", "factory", "industrial"],
    "Telecom": ["telecom", "telecommunications"], "Gaming": ["gaming", "game studio"], "Media & Entertainment": ["media", "entertainment", "streaming", "publishing"],
    "Travel & Hospitality": ["travel", "hospitality", "hotel", "airline"], "Real estate": ["real estate", "proptech"], "Automotive": ["automotive", "mobility", "ev "],
    "Government & Public sector": ["government", "public sector", "ministry"], "Marketing & Advertising": ["advertising", "agency", "adtech", "martech"],
    "Cybersecurity": ["cybersecurity", "security operations"], "AI & Data": ["artificial intelligence", "machine learning", "data platform"],
}


def _header_of(line: str) -> str | None:
    s = re.sub(r"[^a-z& ]", "", line.strip().lower()).strip()
    if not s or len(s) > 40:
        return None
    for sec, names in SECTION_HEADERS.items():
        if s in names:
            return sec
    # tolerate "WORK EXPERIENCE:" style or headers with a trailing word
    for sec, names in SECTION_HEADERS.items():
        for n in names:
            if s.startswith(n) and len(s) - len(n) <= 12 and len(s.split()) <= 4:
                return sec
    return None


# "Skills: Python, SQL" / "Technologies used: React, Node" / "Tools - Excel, Tableau" anywhere in the resume
_INLINE_SKILLS = re.compile(
    r"^\s*[•\-*▪●]?\s*(technical skills|key skills|core skills|skills|tools(?:\s*(?:&|and)\s*technologies)?|technologies(?:\s+used)?|"
    r"tech(?:nology)?\s*stack|frameworks?(?:\s*(?:&|and)\s*libraries)?|libraries|programming languages|databases?|cloud|devops|"
    r"software|platforms|environment|soft skills|competencies|expertise)\s*[:\-–|]\s*(.{3,})$", re.I)


def split_resume_sections(text: str) -> dict[str, str]:
    out: dict[str, list[str]] = {"header": [], "skills": []}
    cur = "header"
    for line in text.splitlines():
        h = _header_of(line)
        if h:
            cur = h
            out.setdefault(cur, [])
            continue
        m = _INLINE_SKILLS.match(line)
        if m and cur != "skills":
            out["skills"].append(m.group(2))  # copy into skills; keep the line in its own section too
        out.setdefault(cur, []).append(line)
    return {k: "\n".join(v).strip() for k, v in out.items()}


_PROTECT = {"ci/cd": "CI-CD-SLASH", "ui/ux": "UI-UX-SLASH", "a/b": "A-B-SLASH", "tcp/ip": "TCP-IP-SLASH", "pl/sql": "PL-SQL-SLASH",
            "i/o": "I-O-SLASH", "r&d": "R-AND-D", "b2b": "B2B", "c/c++": "C, C++"}
_LIST_NOISE = re.compile(r"^(proficient (in|with)|familiar with|knowledge of|working knowledge of|experience (in|with)|expertise in|expert in|"
                         r"hands[- ]on( experience)?( in| with)?|basics? of|good|strong|basic|intermediate|advanced|excellent|fluent in|skilled in)\s+", re.I)
_NOT_SKILLS = {"etc", "others", "other", "and", "various", "tools", "technologies", "technology", "skills", "skill", "languages", "frameworks",
               "libraries", "databases", "platforms", "soft skills", "technical skills", "software", "concepts", "basics", "misc", "miscellaneous",
               "core", "key", "proficient", "intermediate", "advanced", "beginner", "expert", "na", "n/a", "including", "such as"}


def skills_from_list(text: str) -> list[str]:
    """Every item of a skills list, including skills the taxonomy doesn't know.

    Handles "Languages: Python, Java", bullets, pipes, slashes ("HTML/CSS") and parentheses ("JavaScript (ES6, React)").
    """
    if not text:
        return []
    t = text
    for k, v in _PROTECT.items():
        t = re.sub(re.escape(k), v, t, flags=re.I)
    t = re.sub(r"[()\[\]{}]", ",", t)
    t = t.replace("/", ",")
    items: list[str] = []
    for raw in re.split(r"[,;|•·▪●◦►✓\n\t]+|\s+-\s+|\s+and\s+|\s+&\s+", t):
        it = raw.strip(" .:-–*\"'")
        if ":" in it:  # "Languages: Python" → "Python"
            label, _, rest = it.partition(":")
            it = rest.strip() if len(label.split()) <= 4 else it
        it = _LIST_NOISE.sub("", it).strip(" .:-–")
        for k, v in _PROTECT.items():
            it = it.replace(v, k.upper() if len(k) <= 5 else k.title())
        if not it or it.lower() in _NOT_SKILLS:
            continue
        if not re.search(r"[A-Za-z]", it) or len(it) > 40 or len(it.split()) > 4:
            continue
        if re.fullmatch(r"(19|20)\d{2}|\d+(\.\d+)?\+?\s*(years?|yrs?)?", it, re.I):
            continue
        if re.search(r"\b(i|we|my|our|was|were|responsible|developed|worked|using)\b", it, re.I):
            continue  # a sentence fragment, not a skill
        items.append(it)
    out: list[str] = []
    seen: set[str] = set()
    for it in items:
        canon = canonical_skill(it)
        key = canon.lower()
        if key not in seen:
            seen.add(key)
            out.append(canon)
    return out


def _resume_location(header: str) -> tuple[str | None, dict]:
    """City / country written near the top of the resume (used to pre-fill the region)."""
    from ..dedup.normalize import CITY_COUNTRY, canonical_city, country_code

    for line in header.splitlines()[:12]:
        for part in re.split(r"[|•·,;]+|\s{2,}", line):
            p = part.strip(" .")
            if not p or "@" in p or re.search(r"\d{3}", p) or len(p) > 40:
                continue
            city = canonical_city(p)
            if city in CITY_COUNTRY:
                return p, {"countries": [CITY_COUNTRY[city]], "cities": [p], "remote": "my_countries", "anywhere": False}
            code = country_code(p)
            if code and len(p) > 3:
                return p, {"countries": [code], "cities": [], "remote": "my_countries", "anywhere": False}
    return None, {}


def _to_month(mon: str | None, mnum: str | None, year: str | None, yonly: str | None) -> tuple[int, int] | None:
    if mon and year:
        return int(year), _MONTHS[mon[:3].lower()]
    if mnum and year:
        m = int(mnum)
        return (int(year), m) if 1 <= m <= 12 else (int(year), 1)
    if yonly:
        return int(yonly), 1
    return None


def find_date_ranges(text: str, today: date | None = None) -> list[dict]:
    today = today or date.today()
    out = []
    for m in _RANGE.finditer(text):
        g = m.groups()
        start = _to_month(g[0], g[2], g[1] or g[3], g[4])
        if g[10]:
            end = (today.year, today.month)
            current = True
        else:
            end = _to_month(g[5], g[7], g[6] or g[8], g[9])
            current = False
        if not start or not end:
            continue
        if not (1950 <= start[0] <= today.year + 1) or end < start:
            continue
        months = (end[0] - start[0]) * 12 + (end[1] - start[1]) + (1 if not g[4] else 0)
        out.append({"start": f"{start[0]}-{start[1]:02d}", "end": None if current else f"{end[0]}-{end[1]:02d}",
                    "current": current, "months": max(months, 0), "span": (start, end), "pos": m.start(), "text": m.group(0)})
    return out


def _merge_months(ranges: list[dict]) -> int:
    spans = sorted((r["span"][0][0] * 12 + r["span"][0][1], r["span"][1][0] * 12 + r["span"][1][1]) for r in ranges)
    total = 0
    cur_s = cur_e = None
    for s, e in spans:
        if cur_s is None:
            cur_s, cur_e = s, e
        elif s <= cur_e:
            cur_e = max(cur_e, e)
        else:
            total += cur_e - cur_s
            cur_s, cur_e = s, e
    if cur_s is not None:
        total += cur_e - cur_s
    return total


def _parse_experience(section: str) -> list[dict]:
    lines = [ln.strip() for ln in section.splitlines()]
    entries = []
    ranges = find_date_ranges(section)
    offsets = []
    pos = 0
    for ln in section.splitlines():
        offsets.append(pos)
        pos += len(ln) + 1
    for r in ranges:
        idx = max(i for i, o in enumerate(offsets) if o <= r["pos"])
        window = [lines[j] for j in range(max(0, idx - 2), min(len(lines), idx + 3))]
        line_wo_date = lines[idx].replace(r["text"], " ").strip(" |,-–·") if idx < len(lines) else ""
        cands = [line_wo_date] + [w for w in window if w and w != lines[idx]]
        title = company = None
        for c in cands:
            for piece in re.split(r"\s+[|·•@]\s+|\s+at\s+|\s+[-–—]\s+|,\s+", c):
                piece = piece.strip(" |,-–·")
                if not piece or len(piece) > 80 or find_date_ranges(piece):
                    continue
                if title is None and TITLE_WORDS.search(piece) and len(piece.split()) <= 8:
                    title = piece
                elif company is None and piece != title and len(piece.split()) <= 8 and not piece.startswith("•") and re.search(r"[A-Za-z]", piece):
                    company = piece
        # description = lines after the date line until next range line
        entries.append({"title": title, "company": company, "start": r["start"], "end": r["end"], "current": r["current"],
                        "months": r["months"], "_span": r["span"], "_line": idx})
    for i, e in enumerate(entries):
        end_line = entries[i + 1]["_line"] - 2 if i + 1 < len(entries) else len(lines)
        desc = [ln for ln in lines[e["_line"] + 1: max(e["_line"] + 1, end_line)] if ln]
        e["description"] = "\n".join(desc)[:2000]
    return entries


def _years_from_text(text: str) -> float | None:
    m = re.search(r"(\d{1,2}(?:\.\d)?)\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:professional\s+|industry\s+|work\s+|hands-on\s+)?experience", text, re.I)
    return float(m.group(1)) if m else None


def _name(header: str, full: str) -> str | None:
    for line in (header or full).splitlines()[:8]:
        s = line.strip()
        if not s or EMAIL_RE.search(s) or URL_RE.search(s) or re.search(r"\d{3}", s):
            continue
        if re.search(r"resume|curriculum|vitae|\bcv\b", s, re.I):
            continue
        words = s.replace("|", " ").split()
        if 2 <= len(words) <= 4 and all(re.fullmatch(r"[A-Za-z][A-Za-z.'\-]*", w) for w in words):
            return " ".join(w if not w.isupper() else w.title() for w in words)
    return None


def suggest_roles(skills: list[str], titles: list[str], years: float | None) -> list[dict]:
    skillset = {s.lower() for s in skills}
    title_families = {role_family_for_title(t) for t in titles if t}
    title_families.discard(None)
    out = []
    for role in ROLES:
        rs = [s.lower() for s in role["skills"]]
        overlap = [s for s in role["skills"] if s.lower() in skillset]
        skill_score = len(overlap) / min(len(rs), 6)
        fam_bonus = 0.45 if role["family"] in title_families else 0.0
        score = min(1.0, 0.6 * min(skill_score, 1.0) + fam_bonus)
        if score >= 0.3:
            reason = []
            if fam_bonus:
                reason.append("matches your previous job titles")
            if overlap:
                reason.append(f"you have {', '.join(overlap[:5])}")
            out.append({"title": role["title"], "family": role["family"], "score": round(score, 2), "reason": "; ".join(reason)})
    out.sort(key=lambda r: -r["score"])
    # seniority prefix suggestion
    level = seniority_from_years(years)
    for r in out:
        r["suggested_level"] = level
    return out[:8]


def parse_resume(text: str, today: date | None = None) -> dict:
    secs = split_resume_sections(text)
    emails = [m.group(1).lower() for m in EMAIL_RE.finditer(text)]
    urls = URL_RE.findall(text) + re.findall(r"(?:linkedin\.com/in/[\w\-%]+|github\.com/[\w\-]+)", text, re.I)
    links = {"linkedin": None, "github": None, "portfolio": []}
    for u in urls:
        ul = u.lower()
        if "linkedin.com/in/" in ul and not links["linkedin"]:
            links["linkedin"] = u if u.startswith("http") else f"https://{u}"
        elif "github.com/" in ul and not links["github"]:
            links["github"] = u if u.startswith("http") else f"https://{u}"
        elif u.startswith("http") and u not in links["portfolio"] and "linkedin" not in ul and "github" not in ul:
            links["portfolio"].append(u)

    exp_entries = _parse_experience(secs.get("experience", "")) if secs.get("experience") else []
    if not exp_entries:
        # resumes without explicit headers: scan whole text
        exp_entries = [e for e in _parse_experience(text) if e["title"]]
    months = _merge_months([{"span": e["_span"]} for e in exp_entries]) if exp_entries else 0
    years = round(months / 12, 1) if months else _years_from_text(text)
    for e in exp_entries:
        e.pop("_span", None)
        e.pop("_line", None)

    skills_text = secs.get("skills", "")
    skills_strict = extract_skills(text)
    skills_section = extract_skills(skills_text, allow_weak=True) if skills_text else []
    listed = skills_from_list(skills_text)  # everything the candidate listed, known to the taxonomy or not
    all_sk = list(dict.fromkeys(skills_section + listed + skills_strict))
    technical = [s for s in all_sk if not is_soft_skill(s) and skill_category(s) != "Tools"]
    tools = [s for s in all_sk if skill_category(s) == "Tools"]
    soft = [s for s in all_sk if is_soft_skill(s)]

    education = []
    for line in secs.get("education", "").splitlines():
        if DEGREE_RE.search(line):
            yr = re.findall(r"(19|20)\d{2}", line)
            ym = re.findall(r"(?:19|20)\d{2}", line)
            education.append({"degree": line.strip()[:160], "year": ym[-1] if ym else None})
            _ = yr
    if not education:
        for line in text.splitlines():
            if DEGREE_RE.search(line) and len(line) < 160:
                ym = re.findall(r"(?:19|20)\d{2}", line)
                education.append({"degree": line.strip(), "year": ym[-1] if ym else None})
                if len(education) >= 4:
                    break

    def bullets(sec: str, limit: int = 15) -> list[str]:
        items = []
        for ln in secs.get(sec, "").splitlines():
            s = ln.strip(" •-*·▪●–\t")
            if len(s) > 3:
                items.append(s[:300])
        return items[:limit]

    projects = []
    cur = None
    for ln in secs.get("projects", "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if not s[:1] in "•-*·▪●–" and len(s) < 90 and (cur is None or cur["description"]):
            cur = {"name": s.strip(" :"), "description": ""}
            projects.append(cur)
        elif cur is not None:
            cur["description"] = (cur["description"] + "\n" + s.strip(" •-*·▪●–")).strip()[:1200]
    titles = [e["title"] for e in exp_entries if e.get("title")]
    low = text.lower()
    industries = [ind for ind, kws in INDUSTRIES.items() if any(k in low for k in kws)]
    summary = secs.get("summary", "").strip()
    if not summary:
        paras = [p.strip() for p in secs.get("header", "").split("\n\n") if len(p.strip()) > 120]
        summary = paras[0] if paras else ""
    phones = extract_phones(secs.get("header", "") or text[:600])
    location, locations = _resume_location(secs.get("header", "") or text[:800])

    return {
        "name": _name(secs.get("header", ""), text),
        "email": emails[0] if emails else None,
        "phone": phones[0] if phones else None,
        "location": location,
        "locations": locations,
        "links": links,
        "summary": summary[:1500],
        "current_title": titles[0] if titles else None,
        "titles": list(dict.fromkeys(titles)),
        "experience": exp_entries,
        "total_experience_years": years,
        "seniority": seniority_from_years(years),
        "skills": {"technical": technical, "tools": tools, "soft": soft},
        "education": education,
        "certifications": bullets("certifications"),
        "projects": projects[:12],
        "achievements": bullets("achievements"),
        "languages": bullets("languages", 8),
        "industries": industries,
        "suggested_roles": suggest_roles(all_sk, titles, years),
        "method": "algorithmic",
    }
