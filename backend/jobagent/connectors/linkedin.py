"""LinkedIn helpers.

LinkedIn's robots.txt disallows all automated access for generic agents
("User-agent: * / Disallow: /", verified 2026-12-22) and its User Agreement prohibits
scraping. This app therefore NEVER requests linkedin.com pages. LinkedIn jobs and
hiring posts enter the app only through:

* public search-engine results (titles/snippets returned by a search provider you configure),
* LinkedIn job-alert e-mails you import,
* post/job URLs and text you paste.

Original LinkedIn URLs are always preserved so you can open them in your browser.
"""
from __future__ import annotations

import re

from ..dedup.normalize import url_key
from ..models import RawJob

HIRING_PHRASES = re.compile(
    r"\b(we(?:'|’)?re hiring|we are hiring|hiring now|now hiring|#hiring|is hiring|are hiring|looking for (?:a|an)?\s*\w+|open (?:positions?|roles?)|"
    r"job openings?|immediate joiners?|join our team|urgent(?:ly)? (?:hiring|requirement)|vacanc(?:y|ies)|walk-?in)\b", re.I)


def is_linkedin(url: str | None) -> bool:
    return bool(url) and "linkedin.com" in url.lower()


def linkedin_job_id(url: str) -> str | None:
    k = url_key(url) or ""
    m = re.match(r"linkedin\.com/jobs/view/(\d+)", k)
    return m.group(1) if m else None


def linkedin_activity_id(url: str) -> str | None:
    k = url_key(url) or ""
    m = re.match(r"linkedin\.com/activity/(\d+)", k)
    if m:
        return m.group(1)
    m = re.search(r"linkedin\.com/posts/([^/?#]+)", url or "")
    return m.group(1) if m else None


def author_from_post_url(url: str) -> tuple[str | None, str | None]:
    """/posts/<vanity>_<slug>-activity-<id> -> public profile URL /in/<vanity> (derived, not fetched)."""
    m = re.search(r"linkedin\.com/posts/([A-Za-z0-9\-%]+?)_", url or "")
    if not m:
        return None, None
    vanity = m.group(1)
    name_guess = None
    return name_guess, f"https://www.linkedin.com/in/{vanity}"


_JOB_TITLE_PATTERNS = [
    # "Acme hiring Frontend Developer in Bengaluru, Karnataka, India | LinkedIn"
    re.compile(r"^(?P<company>.+?) hiring (?P<title>.+?) in (?P<location>.+?)\s*(?:\||–|-)\s*LinkedIn", re.I),
    # "Frontend Developer - Acme - Bengaluru | LinkedIn"
    re.compile(r"^(?P<title>.+?) [-–] (?P<company>.+?) [-–] (?P<location>.+?)\s*\|\s*LinkedIn", re.I),
    # "Acme hiring Frontend Developer | LinkedIn"
    re.compile(r"^(?P<company>.+?) hiring (?P<title>.+?)\s*(?:\||–|-)\s*LinkedIn", re.I),
    # "Frontend Developer at Acme | LinkedIn"
    re.compile(r"^(?P<title>.+?) at (?P<company>.+?)\s*(?:\||–|-)\s*LinkedIn", re.I),
]


def parse_job_result(url: str, title: str, snippet: str, source: str, posted: str | None = None) -> RawJob | None:
    jid = linkedin_job_id(url)
    if not jid:
        return None
    fields = None
    for p in _JOB_TITLE_PATTERNS:
        m = p.match((title or "").strip())
        if m:
            fields = m.groupdict()
            break
    if not fields:
        t = re.sub(r"\s*\|\s*LinkedIn.*$", "", title or "").strip()
        if not t:
            return None
        fields = {"title": t, "company": None, "location": None}
    return RawJob(
        source=source, source_job_id=f"li-job:{jid}", title=fields["title"].strip(), url=f"https://www.linkedin.com/jobs/view/{jid}/",
        apply_url=f"https://www.linkedin.com/jobs/view/{jid}/", company=(fields.get("company") or "").strip() or None,
        location=(fields.get("location") or "").strip() or None, description=snippet or "", posted_at=posted,
        completeness="partial", live_listing=False, raw={"search_title": title, "snippet": snippet, "linkedin_job_id": jid},
    )


_POST_AUTHOR = [re.compile(r"^(?P<a>.+?) on LinkedIn\s*:", re.I), re.compile(r"^(?P<a>.+?)(?:'s|’s) Post", re.I),
                re.compile(r"\|\s*(?P<a>[^|]+?)\s*$")]


def extract_post_role(text: str, roles: list[str]) -> str | None:
    low = text.lower()
    for r in roles:
        if r and r.lower() in low:
            return r
    m = re.search(r"(?:hiring|looking for|seeking|opening for|need)\s+(?:an?\s+|experienced\s+|talented\s+)*([A-Z][\w/+#.\- ]{2,50}?(?:Developer|Engineer|Designer|Analyst|Manager|Executive|Intern|Scientist|Lead|Specialist|Coordinator|Recruiter|Writer|Associate|Consultant))", text)
    return m.group(1).strip() if m else None


def parse_post_result(url: str, title: str, snippet: str, source: str, roles: list[str], posted: str | None = None) -> RawJob | None:
    if not re.search(r"linkedin\.com/(posts|feed/update)/", url or ""):
        return None
    text = f"{title}\n{snippet}"
    if not HIRING_PHRASES.search(text):
        return None
    author = None
    for p in _POST_AUTHOR:
        m = p.search(title or "")
        if m:
            author = m.group("a").strip()
            break
    _, author_url = author_from_post_url(url)
    role = extract_post_role(text, roles) or "Hiring post"
    company = None
    m = re.search(r"\b(?:at|@|join)\s+([A-Z][\w&.\- ]{1,40}?)(?:[,.!:]|\s+(?:is|are|we|as|in|team)\b)", snippet or "")
    if m:
        company = m.group(1).strip()
    act = linkedin_activity_id(url)
    return RawJob(
        source=source, source_job_id=f"li-post:{act or url}", title=role, url=url, apply_url=url, company=company,
        description=snippet or "", posted_at=posted, kind="post", author_name=author, author_url=author_url,
        completeness="partial", live_listing=False, raw={"search_title": title, "snippet": snippet},
    )
