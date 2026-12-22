"""Search-engine discovery (optional): LinkedIn jobs & hiring posts, ATS boards, career pages.

Uses only a search provider the user configures — no search-engine scraping:
* SearXNG  – free, self-hostable meta-search (JSON output must be enabled on the instance)
* Brave Search API – user's own key (free monthly credit at the time of writing)

Only titles/snippets/URLs returned by the search API are used; result pages on
LinkedIn are never fetched (see linkedin.py).
"""
from __future__ import annotations

import re

from ..models import FetchResult, RawJob
from ..util.http import FetchError
from .base import Connector, FetchContext, SourceInfo, keep
from .linkedin import parse_job_result, parse_post_result

ATS_URL_PATTERNS = [
    ("greenhouse", re.compile(r"(?:job-)?boards(?:\.eu)?\.greenhouse\.io/(?:embed/job_app\?for=)?([A-Za-z0-9_\-]+)", re.I)),
    ("lever", re.compile(r"jobs(?:\.eu)?\.lever\.co/([A-Za-z0-9_\-.]+)", re.I)),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9_\-.%]+)", re.I)),
    ("smartrecruiters", re.compile(r"(?:jobs|careers)\.smartrecruiters\.com/([A-Za-z0-9_\-]+)", re.I)),
    ("recruitee", re.compile(r"https?://([a-z0-9\-]+)\.recruitee\.com", re.I)),
    ("personio", re.compile(r"https?://([a-z0-9\-]+)\.jobs\.personio\.(?:de|com)", re.I)),
    ("workable", re.compile(r"apply\.workable\.com/([A-Za-z0-9_\-]+)", re.I)),
]
_BAD_TOKENS = {"embed", "jobs", "api", "v1", "j", "careers", "search", "en", "www"}


def detect_ats(url: str) -> tuple[str, str] | None:
    for ats, rx in ATS_URL_PATTERNS:
        m = rx.search(url or "")
        if m and m.group(1).lower() not in _BAD_TOKENS:
            return ats, m.group(1)
    return None


async def run_search(ctx: FetchContext, query: str, count: int = 20) -> list[dict]:
    provider = ctx.config.get("provider") or ("brave" if ctx.credentials.get("brave_api_key") else "searxng")
    if provider == "brave":
        key = ctx.credentials.get("brave_api_key")
        if not key:
            raise FetchError("Brave Search API key not configured", "auth")
        data = await ctx.http.get_json("https://api.search.brave.com/res/v1/web/search",
                                       params={"q": query, "count": min(count, 20), "freshness": "pm"},
                                       headers={"X-Subscription-Token": key, "Accept": "application/json"})
        return [{"url": r.get("url"), "title": r.get("title") or "", "snippet": re.sub(r"<[^>]+>", "", r.get("description") or ""),
                 "date": r.get("page_age")} for r in (data.get("web") or {}).get("results", [])]
    base = (ctx.config.get("searxng_url") or "").rstrip("/")
    if not base:
        raise FetchError("SearXNG instance URL not configured", "auth")
    data = await ctx.http.get_json(f"{base}/search", params={"q": query, "format": "json", "time_range": "month"})
    return [{"url": r.get("url"), "title": r.get("title") or "", "snippet": r.get("content") or "",
             "date": r.get("publishedDate")} for r in data.get("results", [])[:count]]


class WebSearch(Connector):
    info = SourceInfo(
        id="web_search", name="Web search (LinkedIn jobs & posts, ATS discovery)", category="search",
        access_method="Your search provider: self-hosted/public SearXNG (free) or Brave Search API (your key)",
        website="https://docs.searxng.org",
        description="Finds publicly indexed LinkedIn job listings and hiring posts, plus new company career boards "
                    "(Greenhouse/Lever/Ashby/…) which are then scanned directly through their official APIs.",
        restrictions="Only search-result titles/snippets are used; LinkedIn pages are never fetched (robots.txt disallows automated access). "
                     "Coverage depends on what the search engine has indexed — not every LinkedIn post is discoverable.",
        credentials=[{"key": "brave_api_key", "label": "Brave Search API key (optional)", "secret": True, "required": False}],
        config_fields=[{"key": "provider", "label": "Provider", "type": "select", "options": ["searxng", "brave"]},
                       {"key": "searxng_url", "label": "SearXNG URL", "type": "text", "help": "e.g. http://127.0.0.1:8888 (JSON format enabled)"},
                       {"key": "linkedin_jobs", "label": "LinkedIn job listings", "type": "bool"},
                       {"key": "linkedin_posts", "label": "LinkedIn hiring posts", "type": "bool"},
                       {"key": "ats_discovery", "label": "Discover company career boards", "type": "bool"}],
        default_enabled=False, min_interval_minutes=120,
    )

    def needs_config(self, ctx):
        provider = ctx.config.get("provider") or ("brave" if ctx.credentials.get("brave_api_key") else "searxng")
        if provider == "brave" and not ctx.credentials.get("brave_api_key"):
            return "Add a Brave Search API key or switch the provider to SearXNG."
        if provider == "searxng" and not ctx.config.get("searxng_url"):
            return "Set a SearXNG instance URL (self-hosted is free) or add a Brave Search API key."
        return None

    async def fetch(self, ctx):
        res = FetchResult()
        roles = ctx.queries(4)
        locs = ctx.location_terms()[:2]
        seen: set[str] = set()
        boards: dict[tuple, dict] = {}
        plans: list[tuple[str, str]] = []
        for role in roles:
            for loc in locs:
                lq = f' "{loc}"' if loc else ""
                if ctx.config.get("linkedin_jobs", True):
                    plans.append(("li_job", f'site:linkedin.com/jobs/view "{role}"{lq}'))
                if ctx.config.get("linkedin_posts", True):
                    plans.append(("li_post", f'site:linkedin.com/posts ("hiring" OR "we\'re hiring" OR "#hiring") "{role}"{lq}'))
            if ctx.config.get("ats_discovery", True):
                plans.append(("ats", f'(site:boards.greenhouse.io OR site:job-boards.greenhouse.io OR site:jobs.lever.co OR site:jobs.ashbyhq.com) "{role}"'))
        errors = 0
        for kind, q in plans:
            if ctx.cancelled or len(res.jobs) >= ctx.limit:
                break
            try:
                results = await run_search(ctx, q)
            except FetchError as e:
                errors += 1
                res.warnings.append(f"search failed: {e}")
                if e.kind in ("auth", "blocked") or errors >= 3:
                    break
                continue
            for r in results:
                url = r.get("url") or ""
                if not url or url in seen:
                    continue
                seen.add(url)
                job: RawJob | None = None
                if kind == "li_job":
                    job = parse_job_result(url, r["title"], r["snippet"], "linkedin_search", r.get("date"))
                elif kind == "li_post":
                    job = parse_post_result(url, r["title"], r["snippet"], "linkedin_search", ctx.roles, r.get("date"))
                else:
                    det = detect_ats(url)
                    if det:
                        boards[(det[0], det[1].lower())] = {"ats": det[0], "token": det[1], "name": None}
                if job and not keep(ctx, res.jobs, job, check_title=(job.kind == "job")):
                    break
        res.discovered_boards = list(boards.values())
        if errors and not res.jobs and not boards:
            res.status, res.error = "failed", "; ".join(res.warnings[:2])
        elif errors:
            res.status = "partial"
        return res
