"""User-initiated imports: job/post URLs, pasted text, and job-alert e-mails (.eml/.mbox).

These are the legitimate paths for portals that forbid automated access
(LinkedIn, Naukri, Indeed, Glassdoor, Foundit, Instahyre, Wellfound, ...).
"""
from __future__ import annotations

import email
import hashlib
import json
import mailbox
import os
import re
import tempfile
from email import policy
from urllib.parse import parse_qs, unquote, urlsplit

from bs4 import BeautifulSoup

from ..dedup.normalize import clean_url, url_key
from ..models import RawJob
from ..nlp.extract import extract_emails
from ..util.http import FetchError, Http
from ..util.text import html_to_text, normalize_ws
from .linkedin import HIRING_PHRASES, author_from_post_url, extract_post_role, is_linkedin, linkedin_activity_id, linkedin_job_id
from .search import detect_ats

# ------------------------------------------------------------------------ JSON-LD


def _as_list(v):
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def find_jobpostings(html_text: str) -> list[dict]:
    soup = BeautifulSoup(html_text, "html.parser")
    out = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or tag.get_text() or "")
        except ValueError:
            continue
        stack = _as_list(data)
        while stack:
            d = stack.pop()
            if isinstance(d, dict):
                t = d.get("@type")
                if t == "JobPosting" or (isinstance(t, list) and "JobPosting" in t):
                    out.append(d)
                stack.extend(_as_list(d.get("@graph")))
            elif isinstance(d, list):
                stack.extend(d)
    return out


def jobposting_to_raw(d: dict, page_url: str, source: str, live: bool = True) -> RawJob:
    org = d.get("hiringOrganization") or {}
    if isinstance(org, str):
        org = {"name": org}
    locs = []
    for jl in _as_list(d.get("jobLocation")):
        addr = (jl or {}).get("address") or {}
        if isinstance(addr, str):
            locs.append(addr)
            continue
        country = addr.get("addressCountry")
        if isinstance(country, dict):
            country = country.get("name")
        locs.append(", ".join(x for x in [addr.get("addressLocality"), addr.get("addressRegion"), country] if x))
    remote = str(d.get("jobLocationType") or "").upper() == "TELECOMMUTE"
    sal = d.get("baseSalary") or {}
    val = sal.get("value") if isinstance(sal, dict) else None
    smin = smax = None
    unit = None
    if isinstance(val, dict):
        smin = val.get("minValue") or val.get("value")
        smax = val.get("maxValue") or val.get("value")
        unit = (val.get("unitText") or "").lower() or None
    ident = d.get("identifier")
    req = ident.get("value") if isinstance(ident, dict) else (ident if isinstance(ident, str) else None)
    emp = d.get("employmentType")
    exp = d.get("experienceRequirements")
    exp_text = None
    if isinstance(exp, dict) and exp.get("monthsOfExperience"):
        try:
            exp_text = f"{float(exp['monthsOfExperience']) / 12:g} years experience"
        except (TypeError, ValueError):
            exp_text = None
    elif isinstance(exp, str):
        exp_text = exp
    url = d.get("url") or page_url
    return RawJob(
        source=source, source_job_id=url_key(url) or url, title=html_to_text(d.get("title") or d.get("name") or ""), url=url,
        apply_url=url, company=org.get("name"), company_website=org.get("sameAs") if isinstance(org.get("sameAs"), str) else None,
        company_logo=org.get("logo") if isinstance(org.get("logo"), str) else None,
        location="; ".join(x for x in locs if x) or ("Remote" if remote else None), work_mode="remote" if remote else None,
        description_html=d.get("description"), posted_at=d.get("datePosted"), valid_through=d.get("validThrough"),
        employment_type=", ".join(emp) if isinstance(emp, list) else emp, salary_min=_f(smin), salary_max=_f(smax),
        salary_currency=sal.get("currency") if isinstance(sal, dict) else None,
        salary_period={"year": "year", "month": "month", "hour": "hour", "day": "day", "week": "week"}.get(unit or ""),
        requisition_id=str(req) if req else None, experience_text=exp_text, live_listing=live,
        raw={"jsonld": True},
    )


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------------- URL import

class ImportNeedsText(Exception):
    """Raised when a URL cannot be fetched (e.g. LinkedIn) — the UI asks the user to paste the text."""


async def import_url(http: Http, url: str, title: str | None = None, company: str | None = None, text: str | None = None) -> list[RawJob]:
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        raise ValueError("Please enter a full http(s) URL")
    if is_linkedin(url):
        if not (title or text):
            raise ImportNeedsText(
                "LinkedIn does not permit automated access, so the app will not open this page. "
                "Paste the job/post text (and optionally title/company) and the original link will be kept.")
        return [import_text(text or "", url=url, title=title, company=company)]
    det = detect_ats(url)
    if det and det[0] in ("greenhouse", "lever"):
        try:
            job = await _ats_single(http, det[0], det[1], url)
            if job:
                return [job]
        except FetchError:
            pass
    try:
        r = await http.fetch_page(url)
    except FetchError as e:
        if title or text:
            return [import_text(text or "", url=url, title=title, company=company)]
        raise ImportNeedsText(f"Could not open the page ({e}). Paste the job text instead; the link will be kept.") from e
    if r.status_code >= 400:
        if title or text:
            return [import_text(text or "", url=url, title=title, company=company)]
        raise ImportNeedsText(f"The page returned HTTP {r.status_code}. Paste the job text instead; the link will be kept.")
    posts = find_jobpostings(r.text)
    if posts:
        jobs = []
        for d in posts[:20]:
            j = jobposting_to_raw(d, str(r.url), "url_import", live=True)
            j.url = url if len(posts) == 1 else j.url
            jobs.append(j)
        return jobs
    soup = BeautifulSoup(r.text, "html.parser")
    og_title = (soup.find("meta", property="og:title") or {}).get("content") if soup.find("meta", property="og:title") else None
    page_title = title or og_title or (soup.title.get_text(strip=True) if soup.title else None)
    main = soup.find("main") or soup.find("article") or soup.body or soup
    body = text or html_to_text(str(main))[:20000]
    if not page_title:
        raise ImportNeedsText("No job information could be recognised on this page. Paste the job text instead.")
    return [import_text(body, url=url, title=page_title, company=company, live=True)]


async def _ats_single(http: Http, ats: str, token: str, url: str) -> RawJob | None:
    if ats == "greenhouse":
        m = re.search(r"/jobs/(\d+)", url) or re.search(r"gh_jid=(\d+)", url)
        if not m:
            return None
        d = await http.get_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs/{m.group(1)}")
        return RawJob(source="greenhouse", source_job_id=f"{token}:{d['id']}", title=d.get("title") or "", url=d.get("absolute_url") or url,
                      apply_url=d.get("absolute_url") or url, company=d.get("company_name") or token.title(),
                      location=(d.get("location") or {}).get("name"), description_html=d.get("content"),
                      posted_at=d.get("first_published") or d.get("updated_at"), requisition_id=d.get("requisition_id"), board=token.lower())
    if ats == "lever":
        m = re.search(r"lever\.co/[^/]+/([0-9a-f\-]{36})", url)
        if not m:
            return None
        d = await http.get_json(f"https://api.lever.co/v0/postings/{token}/{m.group(1)}")
        cat = d.get("categories") or {}
        return RawJob(source="lever", source_job_id=f"{token}:{d['id']}", title=d.get("text") or "", url=d.get("hostedUrl") or url,
                      apply_url=d.get("applyUrl"), company=token.title(), location=cat.get("location"),
                      description=(d.get("descriptionPlain") or "") + "\n\n" + "\n".join(html_to_text(x.get("content")) for x in d.get("lists") or []),
                      posted_at=d.get("createdAt"), employment_type=cat.get("commitment"), board=token.lower())
    return None


# ------------------------------------------------------------------------ text import

def import_text(text: str, url: str | None = None, title: str | None = None, company: str | None = None,
                live: bool = False, roles: list[str] | None = None) -> RawJob:
    text = normalize_ws(text or "")
    is_post = bool(url and re.search(r"linkedin\.com/(posts|feed/update)/", url)) or (not title and bool(HIRING_PHRASES.search(text[:600])))
    if not title:
        title = extract_post_role(text, roles or []) if is_post else None
        if not title:
            first = next((ln for ln in text.splitlines() if 3 < len(ln) < 120), "")
            title = first or "Untitled opportunity"
    if not company:
        m = re.search(r"\b(?:at|@|join)\s+([A-Z][\w&.\- ]{1,40}?)(?:[,.!:\n]|\s+(?:is|are|we|as|in|team)\b)", text)
        company = m.group(1).strip() if m else None
    author_name = author_url = None
    sid = None
    if url and is_linkedin(url):
        jid = linkedin_job_id(url)
        act = linkedin_activity_id(url)
        sid = f"li-job:{jid}" if jid else (f"li-post:{act}" if act else None)
        _, author_url = author_from_post_url(url)
    contacts = [{"email": e, "verification": "publicly_listed", "source_url": url or "user import"} for e in extract_emails(text)]
    return RawJob(
        source="manual_import",
        source_job_id=sid or (url_key(url) if url else None) or f"text:{hashlib.sha1(text[:2000].encode()).hexdigest()[:20]}",
        title=title.strip()[:200], url=clean_url(url) if url else None, apply_url=clean_url(url) if url else None, company=company,
        description=text, kind="post" if is_post else "job", author_name=author_name, author_url=author_url,
        completeness="full" if len(text) > 300 else "partial", live_listing=live, contacts=contacts, raw={"imported": True},
    )


# ------------------------------------------------------------------------ e-mail alerts

PORTAL_LINKS = [
    ("linkedin", re.compile(r"linkedin\.com/(?:comm/)?jobs/view/(\d+)", re.I)),
    ("naukri", re.compile(r"naukri\.com/(?:job-listings-[^?\s\"]*?-(\d{6,}))", re.I)),
    ("indeed", re.compile(r"indeed\.[a-z.]+/(?:rc/clk|viewjob|pagead/clk|m/viewjob)[^\s\"]*?[?&]jk=([0-9a-f]{8,})", re.I)),
    ("glassdoor", re.compile(r"glassdoor\.[a-z.]+/(?:job-listing/[^?\s\"]*?|partner/jobListing\.htm\?[^\s\"]*?)(?:jobListingId|jl)=(\d+)", re.I)),
    ("foundit", re.compile(r"foundit\.(?:in|com|sg|ae)/job/[^?\s\"]*?-(\d{5,})", re.I)),
    ("instahyre", re.compile(r"instahyre\.com/job-(\d+)", re.I)),
    ("wellfound", re.compile(r"wellfound\.com/jobs/(\d+)", re.I)),
    ("cutshort", re.compile(r"cutshort\.io/job/[^?\s\"]*?-([A-Za-z0-9]{6,})", re.I)),
    ("hirist", re.compile(r"hirist\.(?:tech|com)/j/[^?\s\"]*?-(\d{5,})", re.I)),
    ("iimjobs", re.compile(r"iimjobs\.com/j/[^?\s\"]*?-(\d{5,})", re.I)),
]
GENERIC_ANCHORS = re.compile(r"^(view( job| details)?|apply( now)?|see (more|all)( jobs)?|unsubscribe|learn more|more|details|here|save)$", re.I)


def _unwrap(href: str) -> str:
    try:
        q = parse_qs(urlsplit(href).query)
    except ValueError:
        return href
    for k in ("url", "u", "redirect", "target", "dest", "destination"):
        if k in q and q[k] and q[k][0].startswith("http"):
            return unquote(q[k][0])
    return href


def parse_alert_html(html_body: str, sender: str = "") -> list[RawJob]:
    soup = BeautifulSoup(html_body, "html.parser")
    jobs: dict[str, RawJob] = {}
    for a in soup.find_all("a", href=True):
        href = _unwrap(a["href"])
        portal = jid = None
        for name, rx in PORTAL_LINKS:
            m = rx.search(href)
            if m:
                portal, jid = name, m.group(1)
                break
        if not portal or f"{portal}:{jid}" in jobs:
            continue
        text = a.get_text(" ", strip=True)
        container = a
        for _ in range(5):
            if container.parent is None:
                break
            container = container.parent
            if len(container.get_text(" ", strip=True)) > len(text) + 25:
                break
        lines = [ln for ln in (html_to_text(str(container)) or "").splitlines() if ln.strip()]
        if not text or GENERIC_ANCHORS.match(text) or len(text) > 140:
            # title is probably the first line of the container
            text = next((ln for ln in lines if 3 < len(ln) < 140 and not GENERIC_ANCHORS.match(ln)), "")
        if not text:
            continue
        company = location = None
        try:
            idx = next(i for i, ln in enumerate(lines) if text[:40] in ln)
        except StopIteration:
            idx = -1
        after = [ln.strip("• ") for ln in lines[idx + 1: idx + 4]] if idx >= 0 else []
        for ln in after:
            if "·" in ln or " - " in ln:
                parts = [p.strip() for p in re.split(r"·| - ", ln) if p.strip()]
                company = company or parts[0]
                location = location or (parts[1] if len(parts) > 1 else None)
            elif company is None and len(ln) < 80:
                company = ln
            elif location is None and len(ln) < 80:
                location = ln
        url = {"linkedin": f"https://www.linkedin.com/jobs/view/{jid}/"}.get(portal, clean_url(href))
        jobs[f"{portal}:{jid}"] = RawJob(
            source=f"email_{portal}", source_job_id=f"{portal}:{jid}" if portal != "linkedin" else f"li-job:{jid}",
            title=text, url=url, apply_url=url, company=company, location=location, description="",
            completeness="partial", live_listing=False, raw={"alert_sender": sender, "portal": portal},
        )
    return list(jobs.values())


def _message_html(msg) -> str | None:
    body = msg.get_body(preferencelist=("html", "plain"))
    if body is None:
        return None
    try:
        content = body.get_content()
    except (LookupError, ValueError):
        return None
    if body.get_content_type() == "text/plain":
        return "<br>".join(f'<a href="{u}">{u}</a>' if u.startswith("http") else u for u in re.split(r"(\s+)", content))
    return content


def import_email_file(data: bytes, filename: str) -> list[RawJob]:
    name = filename.lower()
    messages = []
    if name.endswith(".mbox") or data.startswith(b"From "):
        fd, path = tempfile.mkstemp(suffix=".mbox")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            box = mailbox.mbox(path, factory=lambda fp: email.message_from_binary_file(fp, policy=policy.default))
            messages = list(box)[:2000]
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
    else:
        messages = [email.message_from_bytes(data, policy=policy.default)]
    out: list[RawJob] = []
    seen = set()
    for msg in messages:
        html_body = _message_html(msg)
        if not html_body:
            continue
        sender = str(msg.get("From", ""))
        for j in parse_alert_html(html_body, sender):
            if j.source_job_id not in seen:
                seen.add(j.source_job_id)
                j.raw["alert_date"] = str(msg.get("Date")) if msg.get("Date") else None  # alert date != posting date
                out.append(j)
    return out
