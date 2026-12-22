"""Public job boards with free, documented APIs or feeds (no keys needed)."""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET

from ..models import FetchResult, RawJob
from ..util.http import FetchError
from ..util.text import html_to_text
from .base import Connector, FetchContext, SourceInfo, keep


def _num(v):
    try:
        f = float(v)
        return f if f > 0 else None
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------------------- Remotive
class Remotive(Connector):
    info = SourceInfo(
        id="remotive", name="Remotive", category="remote_board", access_method="Official public API (remotive.com/api/remote-jobs)",
        website="https://remotive.com", description="Curated remote jobs across tech, marketing, sales, HR, design and more.",
        restrictions="Remotive asks API users to link back to the original listing and not to redistribute jobs to other job sites. "
                     "This app only shows them to you locally and always links to Remotive.",
        attribution="Jobs provided by Remotive — always open the original listing on remotive.com.",
        verified_live="2026-12-22", min_interval_minutes=60,
    )

    async def fetch(self, ctx: FetchContext) -> FetchResult:
        res = FetchResult()
        seen: set = set()
        for q in ctx.queries(5):
            if ctx.cancelled:
                break
            data = await ctx.http.get_json("https://remotive.com/api/remote-jobs", params={"search": q, "limit": 100})
            for j in data.get("jobs", []):
                if j["id"] in seen:
                    continue
                seen.add(j["id"])
                if not keep(ctx, res.jobs, RawJob(
                    source="remotive", source_job_id=str(j["id"]), title=j.get("title") or "", url=j.get("url"), apply_url=j.get("url"),
                    company=j.get("company_name"), company_logo=j.get("company_logo"),
                    location=f"Remote ({j['candidate_required_location']})" if j.get("candidate_required_location") else "Remote",
                    work_mode="remote", description_html=j.get("description"), posted_at=j.get("publication_date"),
                    employment_type=j.get("job_type"), salary_text=j.get("salary") or None, tags=j.get("tags") or [],
                    raw={"id": j["id"], "category": j.get("category")},
                )):
                    return res
        return res


# ------------------------------------------------------------------------------ RemoteOK
class RemoteOK(Connector):
    info = SourceInfo(
        id="remoteok", name="Remote OK", category="remote_board", access_method="Official public JSON feed (remoteok.com/api)",
        website="https://remoteok.com", description="Large remote-jobs feed (mostly tech).",
        restrictions="Terms require linking back to Remote OK and mentioning it as the source.",
        attribution="Jobs via Remote OK (remoteok.com).", verified_live="2026-12-22", min_interval_minutes=60,
    )

    async def fetch(self, ctx):
        res = FetchResult()
        ctx.http.host_intervals["remoteok.com"] = 3.0
        data = await ctx.http.get_json("https://remoteok.com/api")
        for j in data[1:] if isinstance(data, list) else []:
            if not j.get("id") or not j.get("position"):
                continue
            if not keep(ctx, res.jobs, RawJob(
                source="remoteok", source_job_id=str(j["id"]), title=html.unescape(j["position"]), url=j.get("url"),
                apply_url=j.get("apply_url") or j.get("url"), company=j.get("company"), company_logo=j.get("company_logo") or None,
                location=f"Remote ({j['location']})" if j.get("location") else "Remote", work_mode="remote",
                description_html=j.get("description"), posted_at=j.get("date") or j.get("epoch"),
                salary_min=_num(j.get("salary_min")), salary_max=_num(j.get("salary_max")),
                salary_currency="USD" if _num(j.get("salary_max")) else None, salary_period="year" if _num(j.get("salary_max")) else None,
                tags=j.get("tags") or [], raw={"id": j.get("id"), "slug": j.get("slug")},
            )):
                break
        return res


# ----------------------------------------------------------------------------- Arbeitnow
class Arbeitnow(Connector):
    info = SourceInfo(
        id="arbeitnow", name="Arbeitnow", category="job_board", access_method="Official free Job Board API (arbeitnow.com/api/job-board-api)",
        website="https://www.arbeitnow.com", description="Jobs in Germany & Europe (many English-speaking, visa-sponsoring roles) plus remote.",
        restrictions="Free public API for non-commercial use; please link back to Arbeitnow.", attribution="Jobs via Arbeitnow.",
        verified_live="2026-12-22", min_interval_minutes=60,
    )

    async def fetch(self, ctx):
        res = FetchResult()
        url = "https://www.arbeitnow.com/api/job-board-api"
        for _page in range(int(ctx.config.get("pages", 3))):
            if ctx.cancelled or not url:
                break
            data = await ctx.http.get_json(url)
            for j in data.get("data", []):
                title = j.get("title") or ""
                types = j.get("job_types") or []
                if not keep(ctx, res.jobs, RawJob(
                    source="arbeitnow", source_job_id=j.get("slug") or j.get("url"), title=title, url=j.get("url"), apply_url=j.get("url"),
                    company=j.get("company_name"), location=j.get("location"), work_mode="remote" if j.get("remote") else None,
                    description_html=j.get("description"), posted_at=j.get("created_at"),
                    employment_type=types[0] if types else None, tags=j.get("tags") or [], raw={"slug": j.get("slug")},
                )):
                    return res
            url = (data.get("links") or {}).get("next")
        return res


# -------------------------------------------------------------------------------- Jobicy
class Jobicy(Connector):
    info = SourceInfo(
        id="jobicy", name="Jobicy", category="remote_board", access_method="Official public API (jobicy.com/api/v2/remote-jobs)",
        website="https://jobicy.com", description="Remote jobs worldwide with industry, level and salary data.",
        restrictions="Jobicy must be credited with a link and apply buttons must point to the original job URL.",
        attribution="Remote jobs by Jobicy (jobicy.com).", verified_live="2026-12-22", min_interval_minutes=60,
    )

    async def fetch(self, ctx):
        res = FetchResult()
        seen = set()
        for q in ctx.queries(5):
            if ctx.cancelled:
                break
            data = await ctx.http.get_json("https://jobicy.com/api/v2/remote-jobs", params={"count": 50, "tag": q})
            for j in data.get("jobs", []):
                if j["id"] in seen:
                    continue
                seen.add(j["id"])
                jt = j.get("jobType")
                if not keep(ctx, res.jobs, RawJob(
                    source="jobicy", source_job_id=str(j["id"]), title=html.unescape(j.get("jobTitle") or ""), url=j.get("url"),
                    apply_url=j.get("url"), company=j.get("companyName"), company_logo=j.get("companyLogo"),
                    location=f"Remote ({j['jobGeo']})" if j.get("jobGeo") else "Remote", work_mode="remote",
                    description_html=j.get("jobDescription"), posted_at=j.get("pubDate"),
                    employment_type=jt[0] if isinstance(jt, list) and jt else jt, seniority=None,
                    salary_min=_num(j.get("salaryMin") or j.get("annualSalaryMin")), salary_max=_num(j.get("salaryMax") or j.get("annualSalaryMax")),
                    salary_currency=j.get("salaryCurrency"), salary_period="year" if (j.get("salaryMax") or j.get("annualSalaryMax")) else None,
                    experience_text=j.get("jobLevel"), tags=j.get("jobIndustry") or [], raw={"id": j["id"]},
                )):
                    return res
        return res


# ----------------------------------------------------------------------------- Himalayas
class Himalayas(Connector):
    info = SourceInfo(
        id="himalayas", name="Himalayas", category="remote_board", access_method="Official public API (himalayas.app/jobs/api/search)",
        website="https://himalayas.app", description="Large remote-jobs board with location restrictions, seniority, salary and expiry dates.",
        restrictions="Free API; link back to Himalayas.", attribution="Jobs via Himalayas (himalayas.app).",
        verified_live="2026-12-22", min_interval_minutes=60,
    )

    async def fetch(self, ctx):
        res = FetchResult()
        seen = set()
        for q in ctx.queries(5):
            for page in (1, 2):
                if ctx.cancelled:
                    return res
                data = await ctx.http.get_json("https://himalayas.app/jobs/api/search", params={"q": q, "page": page})
                jobs = data.get("jobs", [])
                for j in jobs:
                    gid = j.get("guid") or j.get("applicationLink")
                    if not gid or gid in seen:
                        continue
                    seen.add(gid)
                    restr = j.get("locationRestrictions") or []
                    sen = j.get("seniority") or []
                    if not keep(ctx, res.jobs, RawJob(
                        source="himalayas", source_job_id=gid, title=j.get("title") or "", url=gid, apply_url=j.get("applicationLink") or gid,
                        company=j.get("companyName"), company_logo=j.get("companyLogo"),
                        location=f"Remote ({', '.join(restr)})" if restr else "Remote (worldwide)", work_mode="remote",
                        description_html=j.get("description"), posted_at=j.get("pubDate"), valid_through=j.get("expiryDate"),
                        employment_type=j.get("employmentType"), salary_min=_num(j.get("minSalary")), salary_max=_num(j.get("maxSalary")),
                        salary_currency=j.get("currency"), salary_period=j.get("salaryPeriod") if j.get("minSalary") else None,
                        experience_text=", ".join(sen) if sen else None, tags=j.get("categories") or [],
                        raw={"guid": gid, "companySlug": j.get("companySlug")},
                    )):
                        return res
                if len(jobs) < 20:
                    break
        return res


# ------------------------------------------------------------------------ We Work Remotely
class WeWorkRemotely(Connector):
    info = SourceInfo(
        id="weworkremotely", name="We Work Remotely", category="remote_board", access_method="Official public RSS feed",
        website="https://weworkremotely.com", description="One of the largest remote job boards (programming, design, marketing, support, sales, management).",
        attribution="Jobs via We Work Remotely.", verified_live="2026-12-22", min_interval_minutes=60,
    )

    async def fetch(self, ctx):
        res = FetchResult()
        r = await ctx.http.get("https://weworkremotely.com/remote-jobs.rss")
        if r.status_code >= 400:
            raise FetchError(f"We Work Remotely returned HTTP {r.status_code}", "http", r.status_code)
        root = ET.fromstring(r.content)
        for it in root.iter("item"):
            g = lambda t: (it.findtext(t) or "").strip()  # noqa: E731
            full = g("title")
            company, _, title = full.partition(": ")
            if not title:
                title, company = full, ""
            region = g("region")
            link = g("link") or g("guid")
            if not keep(ctx, res.jobs, RawJob(
                source="weworkremotely", source_job_id=g("guid") or link, title=title, url=link, apply_url=link, company=company or None,
                location=f"Remote ({region})" if region else "Remote", work_mode="remote", description_html=g("description"),
                posted_at=g("pubDate"), employment_type=g("type") or None, tags=[s.strip() for s in re.split(r",|\band\b", g("skills")) if s.strip()],
                raw={"category": g("category")},
            )):
                break
        return res


# ------------------------------------------------------------------- HN "Who is hiring?"
class HackerNewsHiring(Connector):
    info = SourceInfo(
        id="hn_whoishiring", name="Hacker News – Who is hiring?", category="community",
        access_method="Official HN Algolia search API (hn.algolia.com/api/v1)", website="https://news.ycombinator.com",
        description="Monthly community thread where companies post openings directly (startups, many remote roles). Original comment URLs preserved.",
        verified_live="2026-12-22", min_interval_minutes=120,
    )

    async def fetch(self, ctx):
        res = FetchResult()
        stories = await ctx.http.get_json("https://hn.algolia.com/api/v1/search_by_date",
                                          params={"tags": "story,author_whoishiring", "hitsPerPage": 6})
        story = next((h for h in stories.get("hits", []) if "who is hiring" in (h.get("title") or "").lower()), None)
        if not story:
            res.status, res.error = "partial", "Could not locate the current 'Who is hiring?' thread"
            return res
        sid = story["objectID"]
        seen = set()
        for q in ctx.queries(6):
            data = await ctx.http.get_json("https://hn.algolia.com/api/v1/search",
                                           params={"tags": f"comment,story_{sid}", "query": q, "hitsPerPage": 100})
            for h in data.get("hits", []):
                if str(h.get("parent_id")) != str(sid) or h["objectID"] in seen:
                    continue  # only top-level posts are job posts
                seen.add(h["objectID"])
                job = parse_hn_comment(h, sid)
                if job and not keep(ctx, res.jobs, job, check_title=False):
                    return res
        return res


def parse_hn_comment(h: dict, story_id: str) -> RawJob | None:
    text_html = h.get("comment_text") or ""
    text = html_to_text(text_html.replace("<p>", "\n<p>"))
    if not text:
        return None
    first = text.splitlines()[0]
    parts = [p.strip() for p in first.split("|")]
    if len(parts) < 2:
        return None
    company = re.sub(r"\(.*?\)", "", parts[0]).strip() or None
    title = None
    location = None
    emp = None
    extra = []
    for p in parts[1:]:
        pl = p.lower()
        if re.match(r"https?://", p):
            continue
        if title is None and re.search(r"engineer|developer|designer|manager|scientist|analyst|lead|architect|marketer|recruiter|sre|devops|head of|director|specialist|writer|founding", pl):
            title = p
        elif re.search(r"(?i:remote|onsite|on-site|hybrid)|\b[A-Z][a-z]+,? ?[A-Z]{2}\b", p) or any(c in pl for c in ("london", "new york", "sf", "berlin", "bangalore", "usa", "europe")):
            location = f"{location}; {p}" if location else p
        elif re.search(r"full[- ]time|part[- ]time|contract|intern", pl):
            emp = p
        else:
            extra.append(p)
    if not title:
        return None
    urls = re.findall(r"https?://[^\s<>\"]+", first)
    return RawJob(
        source="hn_whoishiring", source_job_id=str(h["objectID"]), title=title[:200], url=f"https://news.ycombinator.com/item?id={h['objectID']}",
        apply_url=urls[0] if urls else None, company=company, location=location, description=text, posted_at=h.get("created_at"),
        employment_type=emp, company_website=urls[0] if urls else None, kind="job",
        raw={"objectID": h["objectID"], "story": story_id, "author": h.get("author")},
    )


BOARD_CONNECTORS = [Remotive, RemoteOK, Arbeitnow, Jobicy, Himalayas, WeWorkRemotely, HackerNewsHiring]
