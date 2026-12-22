"""RawJob -> NormalizedJob."""
from __future__ import annotations

import re

from ..dedup.fingerprint import content_hash, simhash
from ..dedup.normalize import clean_url, company_key, parse_location, title_key, url_key
from ..models import NormalizedJob, RawJob
from ..nlp.extract import (
    detect_employment_type,
    detect_seniority,
    detect_work_mode,
    extract_experience,
    extract_requisition_id,
    extract_salary,
    job_skill_breakdown,
)
from ..util.text import html_to_text, normalize_ws, parse_date

_VISA_YES = re.compile(r"\b(visa sponsorship (is )?(available|provided|offered)|we (can|will|do) sponsor|sponsorship available|relocation and visa support|visa support)\b", re.I)
_VISA_NO = re.compile(r"\b(no visa sponsorship|unable to sponsor|not able to sponsor|cannot sponsor|can't sponsor|without (the need for )?sponsorship|does not (offer|provide) (visa )?sponsorship|must (already )?(be|have) (legally )?(authori[sz]ed|the right) to work)\b", re.I)


def detect_visa(text: str) -> str | None:
    if _VISA_NO.search(text or ""):
        return "no"
    if _VISA_YES.search(text or ""):
        return "yes"
    return None


def normalize(raw: RawJob, extra_skills: list[str] | None = None) -> NormalizedJob:
    title = normalize_ws(raw.title or "").replace("\n", " ")[:300]
    desc = raw.description or html_to_text(raw.description_html)
    desc = desc.strip()
    full_text = "\n".join(x for x in [title, raw.experience_text or "", desc] if x)

    loc = parse_location(raw.location)
    work_mode = raw.work_mode or detect_work_mode(title, raw.location or "", desc)
    if work_mode == "remote":
        loc["remote"] = True
    emp = detect_employment_type(title, desc, raw.employment_type)
    exp_min, exp_max = extract_experience(raw.experience_text or "") if raw.experience_text else (None, None)
    if exp_min is None:
        exp_min, exp_max = extract_experience(desc)
    seniority = raw.seniority or detect_seniority(title, exp_min)

    salary = None
    if raw.salary_min or raw.salary_max:
        salary = {"min": raw.salary_min, "max": raw.salary_max, "currency": raw.salary_currency,
                  "period": raw.salary_period, "text": raw.salary_text, "origin": "source"}
    else:
        s = extract_salary(raw.salary_text or "") or extract_salary(desc[:4000])
        if s:
            s["origin"] = "parsed"
            salary = s
        elif raw.salary_text:
            salary = {"min": None, "max": None, "currency": None, "period": None, "text": raw.salary_text, "origin": "source"}

    skills = job_skill_breakdown(f"{title}\n{desc}\n{' '.join(raw.tags or [])}", extra=extra_skills)
    req_id = raw.requisition_id or extract_requisition_id(desc)

    url = clean_url(raw.url) or raw.url
    apply_url = clean_url(raw.apply_url) or raw.apply_url
    fp_text = desc if len(desc) > 200 else f"{title} {desc}"
    return NormalizedJob(
        raw=raw,
        title=title,
        title_key=title_key(title),
        company_name=(raw.company or "").strip() or None,
        company_key=company_key(raw.company),
        location_text=(raw.location or "").strip() or None,
        location=loc,
        work_mode=work_mode,
        employment_type=emp,
        experience_min=exp_min,
        experience_max=exp_max,
        seniority=seniority,
        salary=salary,
        description=desc,
        description_html=raw.description_html,
        skills=skills,
        requisition_id=req_id,
        url=url,
        url_key=url_key(raw.url),
        apply_url=apply_url,
        apply_url_key=url_key(raw.apply_url),
        content_hash=content_hash(desc),
        simhash=simhash(fp_text),
        posted_at=parse_date(raw.posted_at) if raw.posted_at else None,
        valid_through=parse_date(raw.valid_through) if raw.valid_through else None,
        visa_sponsorship=detect_visa(desc),
    )
