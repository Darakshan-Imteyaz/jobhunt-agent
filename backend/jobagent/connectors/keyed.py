"""Optional sources that need a FREE user-provided key (never mandatory).

These connectors are implemented against the providers' public documentation, but could
not be exercised live during development without the user's own credentials; the
Source Management screen shows them as "needs configuration" until a key is added and
"Test" succeeds.
"""
from __future__ import annotations

import base64
import re

from ..models import FetchResult, RawJob
from ..util.http import FetchError
from ..util.text import html_to_text
from .base import Connector, FetchContext, SourceInfo, keep

ADZUNA_COUNTRIES = {"gb", "us", "at", "au", "be", "br", "ca", "ch", "de", "es", "fr", "in", "it", "mx", "nl", "nz", "pl", "sg", "za"}


class Adzuna(Connector):
    info = SourceInfo(
        id="adzuna", name="Adzuna", category="aggregator", access_method="Official REST API (free developer key)",
        website="https://developer.adzuna.com", description="Large aggregator covering 19 countries incl. India, UK, US, Germany, Netherlands, Canada, Australia.",
        restrictions="Free tier has daily/monthly request limits. Descriptions are truncated snippets; predicted salaries are ignored.",
        credentials=[{"key": "app_id", "label": "Application ID", "secret": False, "required": True},
                     {"key": "app_key", "label": "Application Key", "secret": True, "required": True}],
        config_fields=[{"key": "countries", "label": "Countries (ISO codes)", "type": "list", "help": "Defaults to your preferred countries or gb,us,in"}],
        default_enabled=False, min_interval_minutes=60,
    )

    async def fetch(self, ctx):
        res = FetchResult()
        countries = [c.lower() for c in (ctx.config.get("countries") or (ctx.prefs.get("locations") or {}).get("countries") or ["gb", "us", "in"])]
        countries = [("gb" if c == "uk" else c) for c in countries if ("gb" if c == "uk" else c) in ADZUNA_COUNTRIES][:4]
        if not countries:
            res.status, res.error = "partial", "None of your countries is covered by Adzuna"
            return res
        cities = (ctx.prefs.get("locations") or {}).get("cities") or [""]
        for country in countries:
            for q in ctx.queries(4):
                for where in cities[:3]:
                    params = {"app_id": ctx.credentials["app_id"], "app_key": ctx.credentials["app_key"], "results_per_page": 50,
                              "what": q, "content-type": "application/json", "max_days_old": ctx.prefs.get("posted_within_days") or 30}
                    if where:
                        params["where"] = where
                    data = await ctx.http.get_json(f"https://api.adzuna.com/v1/api/jobs/{country}/search/1", params=params)
                    for j in data.get("results", []):
                        predicted = str(j.get("salary_is_predicted")) == "1"
                        if not keep(ctx, res.jobs, RawJob(
                            source="adzuna", source_job_id=str(j.get("id")), title=html_to_text(j.get("title")), url=j.get("redirect_url"),
                            apply_url=j.get("redirect_url"), company=(j.get("company") or {}).get("display_name"),
                            location=(j.get("location") or {}).get("display_name"), description=html_to_text(j.get("description")),
                            posted_at=j.get("created"), employment_type=j.get("contract_time") or j.get("contract_type"),
                            salary_min=None if predicted else j.get("salary_min"), salary_max=None if predicted else j.get("salary_max"),
                            completeness="partial", raw={"id": j.get("id"), "category": (j.get("category") or {}).get("label"), "country": country},
                        )):
                            return res
        return res


class Jooble(Connector):
    info = SourceInfo(
        id="jooble", name="Jooble", category="aggregator", access_method="Official REST API (free key on request)",
        website="https://jooble.org/api/about", description="Worldwide job aggregator (70+ countries).",
        restrictions="Free key issued by Jooble on request; snippets only.",
        credentials=[{"key": "api_key", "label": "API key", "secret": True, "required": True}], default_enabled=False, min_interval_minutes=60,
    )

    async def fetch(self, ctx):
        res = FetchResult()
        for q in ctx.queries(4):
            for loc in ctx.location_terms()[:3]:
                data = await ctx.http.post_json(f"https://jooble.org/api/{ctx.credentials['api_key']}", {"keywords": q, "location": loc, "page": "1"})
                for j in data.get("jobs", []):
                    if not keep(ctx, res.jobs, RawJob(
                        source="jooble", source_job_id=str(j.get("id") or j.get("link")), title=html_to_text(j.get("title")), url=j.get("link"),
                        apply_url=j.get("link"), company=j.get("company") or None, location=j.get("location") or None,
                        description=html_to_text(j.get("snippet")), posted_at=j.get("updated"), employment_type=j.get("type") or None,
                        salary_text=j.get("salary") or None, completeness="partial", raw={"source": j.get("source")},
                    )):
                        return res
        return res


HIRING_RE = re.compile(r"\[\s*hiring\s*\]|\bwe(?:'re| are) hiring\b|\bhiring\b", re.I)


class Reddit(Connector):
    info = SourceInfo(
        id="reddit", name="Reddit hiring posts", category="community",
        access_method="Official Reddit OAuth API (your own free 'script' app credentials)", website="https://www.reddit.com/prefs/apps",
        description="[Hiring] posts from job subreddits such as r/forhire, r/jobbit, r/hiring, r/remotejs, r/developersIndia.",
        restrictions="Reddit blocks unauthenticated access (HTTP 403 verified 2026-12-22). Requires your own Reddit app "
                     "(client id/secret, app-only access); subject to Reddit's API terms and rate limits.",
        credentials=[{"key": "client_id", "label": "Client ID", "secret": False, "required": True},
                     {"key": "client_secret", "label": "Client secret", "secret": True, "required": True}],
        config_fields=[{"key": "subreddits", "label": "Subreddits", "type": "list", "help": "forhire, jobbit, hiring, remotejs"}],
        default_enabled=False, min_interval_minutes=60,
    )

    async def fetch(self, ctx):
        res = FetchResult()
        basic = base64.b64encode(f"{ctx.credentials['client_id']}:{ctx.credentials['client_secret']}".encode()).decode()
        r = await ctx.http.request("POST", "https://www.reddit.com/api/v1/access_token", data={"grant_type": "client_credentials"},
                                   headers={"Authorization": f"Basic {basic}"})
        if r.status_code >= 400:
            raise FetchError(f"Reddit authentication failed (HTTP {r.status_code})", "auth", r.status_code)
        token = r.json().get("access_token")
        subs = ctx.config.get("subreddits") or ["forhire", "jobbit", "hiring", "remotejs", "developersIndia"]
        for sub in subs[:8]:
            data = await ctx.http.get_json(f"https://oauth.reddit.com/r/{sub}/new", params={"limit": 100},
                                           headers={"Authorization": f"Bearer {token}"})
            for c in (data.get("data") or {}).get("children", []):
                p = c.get("data") or {}
                title = p.get("title") or ""
                flair = (p.get("link_flair_text") or "").lower()
                if not (HIRING_RE.search(title) or "hiring" in flair) or "for hire" in title.lower():
                    continue
                body = p.get("selftext") or ""
                if not ctx.relevant(re.sub(r"\[.*?\]", "", title)) and not any(q.lower() in body.lower() for q in ctx.queries()):
                    continue
                url = f"https://www.reddit.com{p.get('permalink')}"
                if not keep(ctx, res.jobs, RawJob(
                    source="reddit", source_job_id=p.get("id"), title=re.sub(r"\[.*?\]\s*", "", title).strip()[:200], url=url,
                    apply_url=p.get("url") if p.get("url") and "reddit.com" not in p.get("url", "") else url,
                    description=body, posted_at=p.get("created_utc"), kind="post", author_name=f"u/{p.get('author')}",
                    author_url=f"https://www.reddit.com/user/{p.get('author')}", live_listing=True,
                    raw={"subreddit": sub, "id": p.get("id")},
                ), check_title=False):
                    return res
        return res


KEYED_CONNECTORS = [Adzuna, Jooble, Reddit]
