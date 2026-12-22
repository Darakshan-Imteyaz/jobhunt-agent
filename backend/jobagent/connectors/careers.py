"""Official company career pages (for watched companies that don't use a supported ATS).

Fetches the careers page (robots.txt respected), reads schema.org JobPosting JSON-LD
on the page and on up to N linked job pages on the same site. Many career sites embed
this markup for Google Jobs, so this works for a large number of companies without any
site-specific scraping.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from ..models import FetchResult
from ..util.http import FetchError
from .base import Connector, SourceInfo, keep
from .imports import find_jobpostings, jobposting_to_raw
from .search import detect_ats

JOB_LINK = re.compile(r"/(jobs?|careers?|positions?|openings?|vacanc(?:y|ies)|role|opportunit(?:y|ies))/", re.I)


class CompanyCareers(Connector):
    info = SourceInfo(
        id="company_careers", name="Company career pages", category="ats",
        access_method="Official career pages (schema.org JobPosting markup), robots.txt respected",
        website="", description="Career pages of companies you watch. Supported ATS boards found on the page are routed to their official API.",
        restrictions="Only pages allowed by robots.txt are read; pages without structured JobPosting data can't be parsed reliably and are reported.",
        min_interval_minutes=360,
    )
    max_pages = 25

    def needs_config(self, ctx):
        if not [c for c in ctx.watched_companies if c.get("careers_url") and not c.get("ats_type")]:
            return "Watch a company and set its careers page URL (Companies → Watch)."
        return None

    async def fetch(self, ctx):
        res = FetchResult()
        for comp in [c for c in ctx.watched_companies if c.get("careers_url") and not c.get("ats_type")]:
            if ctx.cancelled:
                break
            url = comp["careers_url"]
            try:
                r = await ctx.http.fetch_page(url)
            except FetchError as e:
                res.warnings.append(f"{comp['name']}: {e}")
                continue
            if r.status_code >= 400:
                res.warnings.append(f"{comp['name']}: careers page returned HTTP {r.status_code}")
                continue
            det = detect_ats(str(r.url)) or _ats_in_page(r.text)
            if det:
                res.discovered_boards.append({"ats": det[0], "token": det[1], "name": comp["name"], "company_id": comp.get("id")})
                continue
            postings = find_jobpostings(r.text)
            pages = 0
            if not postings:
                soup = BeautifulSoup(r.text, "html.parser")
                host = urlsplit(str(r.url)).hostname
                links = []
                for a in soup.find_all("a", href=True):
                    u = urljoin(str(r.url), a["href"]).split("#")[0]
                    if urlsplit(u).hostname == host and JOB_LINK.search(urlsplit(u).path) and u not in links and u.rstrip("/") != str(r.url).rstrip("/"):
                        if ctx.relevant(a.get_text(" ", strip=True)):
                            links.append(u)
                for u in links[: self.max_pages]:
                    try:
                        pr = await ctx.http.fetch_page(u)
                    except FetchError:
                        continue
                    pages += 1
                    for d in find_jobpostings(pr.text):
                        d.setdefault("url", u)
                        postings.append(d)
            if not postings:
                res.warnings.append(f"{comp['name']}: no structured job data found on {url} (checked {pages} linked pages)")
            for d in postings:
                job = jobposting_to_raw(d, d.get("url") or url, "company_careers", live=True)
                job.company = job.company or comp["name"]
                if not keep(ctx, res.jobs, job):
                    return res
        if res.warnings and not res.jobs and not res.discovered_boards:
            res.status = "partial"
        return res


def _ats_in_page(html_text: str):
    for m in re.finditer(r"https?://[^\s\"'<>]+", html_text[:400000]):
        det = detect_ats(m.group(0))
        if det:
            return det
    return None
