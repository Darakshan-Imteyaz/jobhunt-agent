"""Connectors for public ATS job-board APIs (official, documented, unauthenticated).

Each board is fetched completely, which lets the status monitor detect closed jobs:
a job that disappears from a fully fetched official board is reliable closure evidence.
"""
from __future__ import annotations

import asyncio
import json
import xml.etree.ElementTree as ET
from importlib import resources

from ..models import FetchResult, RawJob
from ..util.http import FetchError
from ..util.text import html_to_text
from .base import Connector, FetchContext, SourceInfo

_SEED: dict | None = None


def seed_boards(ats: str) -> list[dict]:
    global _SEED
    if _SEED is None:
        _SEED = json.loads(resources.files("jobagent").joinpath("data/seed_boards.json").read_text(encoding="utf-8"))
    return list(_SEED.get(ats, []))


class ATSConnector(Connector):
    ats = ""
    detail_limit = 60

    def boards(self, ctx: FetchContext) -> list[dict]:
        boards: dict[str, dict] = {}
        if ctx.config.get("use_seed_boards", True):
            for b in seed_boards(self.ats):
                boards[b["token"].lower()] = b
        for b in ctx.config.get("boards") or []:
            if isinstance(b, str):
                b = {"token": b, "name": None}
            if b.get("token"):
                boards[b["token"].lower()] = b
        for c in ctx.watched_companies:
            if c.get("ats_type") == self.ats and c.get("ats_token"):
                boards[c["ats_token"].lower()] = {"token": c["ats_token"], "name": c.get("name")}
        for t in ctx.config.get("disabled_boards") or []:
            boards.pop(str(t).lower(), None)
        return list(boards.values())

    def needs_config(self, ctx: FetchContext) -> str | None:
        if not self.boards(ctx):
            return f"No {self.info.name} boards configured. Watch a company that uses {self.info.name} or add board tokens."
        return None

    async def fetch(self, ctx: FetchContext) -> FetchResult:
        res = FetchResult()
        boards = self.boards(ctx)
        failures = 0
        for b in boards:
            if ctx.cancelled or len(res.jobs) >= ctx.limit:
                break
            listed: set[str] = set()
            try:
                jobs = await self.fetch_board(ctx, b, listed)
            except FetchError as e:
                failures += 1
                res.warnings.append(f"{b['token']}: {e}")
                ctx.log(f"{self.info.name} board '{b['token']}' failed: {e}")
                continue
            if listed:
                res.board_listings[b["token"].lower()] = listed
            res.jobs.extend(jobs[: max(0, ctx.limit - len(res.jobs))])
        if failures and failures == len(boards):
            res.status, res.error = "failed", "; ".join(res.warnings[:3])
        elif failures:
            res.status = "partial"
        return res

    async def fetch_board(self, ctx: FetchContext, board: dict, listed: set[str]) -> list[RawJob]:  # pragma: no cover
        """Return relevant jobs; add EVERY listed source_job_id to ``listed`` only if the board was fetched completely."""
        raise NotImplementedError


# --------------------------------------------------------------------------- Greenhouse
class Greenhouse(ATSConnector):
    ats = "greenhouse"
    info = SourceInfo(
        id="greenhouse", name="Greenhouse", category="ats", access_method="Official public Job Board API (boards-api.greenhouse.io)",
        website="https://www.greenhouse.com", description="Company career boards hosted on Greenhouse. Very reliable, includes requisition IDs.",
        config_fields=[{"key": "boards", "label": "Board tokens", "type": "boards", "help": "e.g. 'stripe' from boards.greenhouse.io/stripe"},
                       {"key": "use_seed_boards", "label": "Include built-in company list", "type": "bool"}],
        verified_live="2026-12-22", min_interval_minutes=180,
    )

    async def fetch_board(self, ctx, board, listed):
        t = board["token"]
        data = await ctx.http.get_json(f"https://boards-api.greenhouse.io/v1/boards/{t}/jobs")
        out = []
        details = 0
        for j in data.get("jobs", []):
            listed.add(f"{t}:{j['id']}")
        for j in data.get("jobs", []):
            title = j.get("title") or ""
            if not ctx.relevant(title):
                continue
            desc_html = None
            if details < self.detail_limit:
                try:
                    d = await ctx.http.get_json(f"https://boards-api.greenhouse.io/v1/boards/{t}/jobs/{j['id']}")
                    desc_html = d.get("content")
                    details += 1
                except FetchError:
                    pass
            out.append(RawJob(
                source=self.info.id, source_job_id=f"{t}:{j['id']}", title=title, url=j.get("absolute_url"),
                apply_url=j.get("absolute_url"), company=j.get("company_name") or board.get("name") or t.title(),
                location=(j.get("location") or {}).get("name"), description_html=desc_html,
                posted_at=j.get("first_published") or j.get("updated_at"), valid_through=j.get("application_deadline"),
                department=", ".join(d.get("name", "") for d in j.get("departments") or []) or None,
                requisition_id=j.get("requisition_id"), board=t.lower(),
                completeness="full" if desc_html else "partial", raw={k: j.get(k) for k in ("id", "title", "location", "updated_at", "requisition_id")},
            ))
        return out


# ------------------------------------------------------------------------------- Lever
class Lever(ATSConnector):
    ats = "lever"
    info = SourceInfo(
        id="lever", name="Lever", category="ats", access_method="Official public Postings API (api.lever.co/v0/postings)",
        website="https://www.lever.co", description="Company career boards hosted on Lever (jobs.lever.co).",
        config_fields=[{"key": "boards", "label": "Company slugs", "type": "boards", "help": "e.g. 'palantir' from jobs.lever.co/palantir"},
                       {"key": "use_seed_boards", "label": "Include built-in company list", "type": "bool"}],
        verified_live="2026-12-22", min_interval_minutes=180,
    )

    async def fetch_board(self, ctx, board, listed):
        t = board["token"]
        try:
            data = await ctx.http.get_json(f"https://api.lever.co/v0/postings/{t}?mode=json")
        except FetchError as e:
            if e.kind == "not_found":
                data = await ctx.http.get_json(f"https://api.eu.lever.co/v0/postings/{t}?mode=json")
            else:
                raise
        if isinstance(data, dict):
            raise FetchError(f"Lever board '{t}' not found", "not_found", 404)
        out = []
        listed.update(f"{t}:{j['id']}" for j in data if j.get("id"))
        for j in data:
            title = j.get("text") or ""
            if not ctx.relevant(title):
                continue
            cat = j.get("categories") or {}
            parts = [j.get("openingPlain") or "", j.get("descriptionPlain") or ""]
            for lst in j.get("lists") or []:
                parts.append(f"{lst.get('text', '')}:\n{html_to_text(lst.get('content'))}")
            parts.append(j.get("additionalPlain") or "")
            sal = j.get("salaryRange") or {}
            wt = (j.get("workplaceType") or "").lower()
            out.append(RawJob(
                source=self.info.id, source_job_id=f"{t}:{j['id']}", title=title, url=j.get("hostedUrl"), apply_url=j.get("applyUrl"),
                company=board.get("name") or t.title(), location=cat.get("location"), description="\n\n".join(p for p in parts if p).strip(),
                posted_at=j.get("createdAt"), employment_type=cat.get("commitment"), department=cat.get("team") or cat.get("department"),
                work_mode={"remote": "remote", "hybrid": "hybrid", "on-site": "onsite", "onsite": "onsite"}.get(wt),
                salary_min=sal.get("min"), salary_max=sal.get("max"), salary_currency=sal.get("currency"),
                salary_period={"per-year-salary": "year", "per-month-salary": "month", "per-hour-wage": "hour"}.get(sal.get("interval") or ""),
                board=t.lower(), raw={"id": j.get("id"), "categories": cat},
            ))
        return out


# ------------------------------------------------------------------------------- Ashby
class Ashby(ATSConnector):
    ats = "ashby"
    info = SourceInfo(
        id="ashby", name="Ashby", category="ats", access_method="Official public Job Posting API (api.ashbyhq.com/posting-api)",
        website="https://www.ashbyhq.com", description="Company career boards hosted on Ashby (jobs.ashbyhq.com).",
        config_fields=[{"key": "boards", "label": "Board names", "type": "boards", "help": "e.g. 'ramp' from jobs.ashbyhq.com/ramp"},
                       {"key": "use_seed_boards", "label": "Include built-in company list", "type": "bool"}],
        verified_live="2026-12-22", min_interval_minutes=180,
    )

    async def fetch_board(self, ctx, board, listed):
        t = board["token"]
        data = await ctx.http.get_json(f"https://api.ashbyhq.com/posting-api/job-board/{t}?includeCompensation=true")
        out = []
        for j in data.get("jobs", []):
            if j.get("isListed") is False:
                continue
            listed.add(f"{t}:{j['id']}")
            title = j.get("title") or ""
            if not ctx.relevant(title):
                continue
            comp = j.get("compensation") or {}
            wt = (j.get("workplaceType") or "").lower()
            out.append(RawJob(
                source=self.info.id, source_job_id=f"{t}:{j['id']}", title=title, url=j.get("jobUrl"), apply_url=j.get("applyUrl"),
                company=board.get("name") or t.title(), location=j.get("location"), description_html=j.get("descriptionHtml"),
                description=j.get("descriptionPlain"), posted_at=j.get("publishedAt"), employment_type=j.get("employmentType"),
                work_mode="remote" if j.get("isRemote") or wt == "remote" else {"hybrid": "hybrid", "onsite": "onsite"}.get(wt),
                department=j.get("department") or j.get("team"),
                salary_text=comp.get("compensationTierSummary") if j.get("shouldDisplayCompensationOnJobPostings", True) else None,
                board=t.lower(), raw={"id": j.get("id")},
            ))
        return out


# ---------------------------------------------------------------------- SmartRecruiters
class SmartRecruiters(ATSConnector):
    ats = "smartrecruiters"
    detail_limit = 40
    info = SourceInfo(
        id="smartrecruiters", name="SmartRecruiters", category="ats", access_method="Official public Posting API (api.smartrecruiters.com/v1)",
        website="https://www.smartrecruiters.com", description="Large-enterprise career boards hosted on SmartRecruiters.",
        config_fields=[{"key": "boards", "label": "Company identifiers", "type": "boards", "help": "e.g. 'BoschGroup' from jobs.smartrecruiters.com/BoschGroup"},
                       {"key": "use_seed_boards", "label": "Include built-in company list", "type": "bool"}],
        verified_live="2026-12-22", min_interval_minutes=180,
    )

    async def fetch_board(self, ctx, board, listed):
        # keyword-searched listing is never complete -> ``listed`` stays empty (no closure inference)
        t = board["token"]
        out: list[RawJob] = []
        details = 0
        offset = 0
        queries = ctx.queries(4)
        seen: set[str] = set()
        # Large boards (thousands of postings): use the server-side keyword search per role
        for q in queries:
            offset = 0
            while offset < 300:
                data = await ctx.http.get_json(f"https://api.smartrecruiters.com/v1/companies/{t}/postings",
                                               params={"limit": 100, "offset": offset, "q": q})
                content = data.get("content", [])
                for j in content:
                    if j["id"] in seen:
                        continue
                    seen.add(j["id"])
                    title = j.get("name") or ""
                    if not ctx.relevant(title):
                        continue
                    loc = j.get("location") or {}
                    desc = None
                    if details < self.detail_limit:
                        try:
                            d = await ctx.http.get_json(f"https://api.smartrecruiters.com/v1/companies/{t}/postings/{j['id']}")
                            secs = ((d.get("jobAd") or {}).get("sections") or {})
                            desc = "\n\n".join(f"{(s or {}).get('title', '')}\n{html_to_text((s or {}).get('text'))}" for s in secs.values() if s)
                            details += 1
                        except FetchError:
                            pass
                    out.append(RawJob(
                        source=self.info.id, source_job_id=f"{t}:{j['id']}", title=title,
                        url=f"https://jobs.smartrecruiters.com/{t}/{j['id']}", apply_url=f"https://jobs.smartrecruiters.com/{t}/{j['id']}",
                        company=(j.get("company") or {}).get("name") or board.get("name") or t,
                        location=loc.get("fullLocation") or ", ".join(x for x in [loc.get("city"), loc.get("region"), (loc.get("country") or "").upper()] if x),
                        work_mode="remote" if loc.get("remote") else ("hybrid" if loc.get("hybrid") else None),
                        description=desc, posted_at=j.get("releasedDate"),
                        employment_type=(j.get("typeOfEmployment") or {}).get("label"),
                        experience_text=(j.get("experienceLevel") or {}).get("label"),
                        department=(j.get("department") or {}).get("label"), requisition_id=j.get("refNumber"),
                        board=None,  # keyword-filtered listing is not a complete board -> no closure inference
                        completeness="full" if desc else "partial", raw={"id": j.get("id")},
                    ))
                if len(content) < 100:
                    break
                offset += 100
        return out


# ------------------------------------------------------------------------------ Recruitee
class Recruitee(ATSConnector):
    ats = "recruitee"
    info = SourceInfo(
        id="recruitee", name="Recruitee", category="ats", access_method="Official public Careers Site API ({company}.recruitee.com/api/offers)",
        website="https://recruitee.com", description="Career sites hosted on Recruitee (popular in Europe).",
        config_fields=[{"key": "boards", "label": "Company subdomains", "type": "boards", "help": "e.g. 'bunq' from bunq.recruitee.com"},
                       {"key": "use_seed_boards", "label": "Include built-in company list", "type": "bool"}],
        verified_live="2026-12-22", min_interval_minutes=180,
    )

    async def fetch_board(self, ctx, board, listed):
        t = board["token"]
        data = await ctx.http.get_json(f"https://{t}.recruitee.com/api/offers/")
        out = []
        listed.update(f"{t}:{j['id']}" for j in data.get("offers", []))
        for j in data.get("offers", []):
            title = j.get("title") or ""
            if not ctx.relevant(title):
                continue
            sal = j.get("salary") or {}
            desc_html = (j.get("description") or "") + "<h3>Requirements</h3>" + (j.get("requirements") or "")
            contacts = []
            if j.get("mailbox_email"):
                contacts.append({"email": j["mailbox_email"], "designation": "Application inbox (Recruitee)",
                                 "source_url": j.get("careers_url"), "verification": "publicly_listed"})
            out.append(RawJob(
                source=self.info.id, source_job_id=f"{t}:{j['id']}", title=title, url=j.get("careers_url"),
                apply_url=j.get("careers_apply_url") or j.get("careers_url"), company=j.get("company_name") or board.get("name") or t,
                location=j.get("location") or ", ".join(x for x in [j.get("city"), j.get("country")] if x),
                work_mode="remote" if j.get("remote") else "hybrid" if j.get("hybrid") else "onsite" if j.get("on_site") else None,
                description_html=desc_html, posted_at=j.get("published_at"), valid_through=j.get("close_at"),
                employment_type=j.get("employment_type_code"), department=j.get("department"),
                salary_min=_f(sal.get("min")), salary_max=_f(sal.get("max")), salary_currency=sal.get("currency"),
                salary_period=sal.get("period"), experience_text=j.get("experience_code"), board=t.lower(), contacts=contacts,
                raw={"id": j.get("id"), "slug": j.get("slug")},
            ))
        return out


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------------------- Personio
class Personio(ATSConnector):
    ats = "personio"
    info = SourceInfo(
        id="personio", name="Personio", category="ats", access_method="Official public XML job feed ({company}.jobs.personio.de/xml)",
        website="https://www.personio.com", description="Career pages hosted on Personio (common for European SMEs).",
        config_fields=[{"key": "boards", "label": "Company subdomains", "type": "boards", "help": "e.g. 'acme' from acme.jobs.personio.de"},
                       {"key": "use_seed_boards", "label": "Include built-in company list", "type": "bool"}],
        verified_live="2026-12-22", min_interval_minutes=180,
    )

    async def fetch_board(self, ctx, board, listed):
        t = board["token"]
        r = await ctx.http.get(f"https://{t}.jobs.personio.de/xml?language=en")
        if r.status_code >= 400:
            raise FetchError(f"Personio board '{t}' returned HTTP {r.status_code}", "not_found" if r.status_code == 404 else "http", r.status_code)
        try:
            root = ET.fromstring(r.content)
        except ET.ParseError as e:
            raise FetchError(f"invalid XML from Personio board '{t}'") from e
        out = []
        listed.update(f"{t}:{(p.findtext('id') or '').strip()}" for p in root.findall("position"))
        for p in root.findall("position"):
            g = lambda tag: (p.findtext(tag) or "").strip() or None  # noqa: E731
            title = g("name") or ""
            if not ctx.relevant(title):
                continue
            descs = []
            for jd in p.findall("jobDescriptions/jobDescription"):
                descs.append(f"<h3>{jd.findtext('name') or ''}</h3>{jd.findtext('value') or ''}")
            pid = g("id")
            out.append(RawJob(
                source=self.info.id, source_job_id=f"{t}:{pid}", title=title, url=f"https://{t}.jobs.personio.de/job/{pid}",
                apply_url=f"https://{t}.jobs.personio.de/job/{pid}#apply", company=g("subcompany") or board.get("name") or t,
                location=g("office"), description_html="".join(descs), posted_at=g("createdAt"),
                employment_type=g("employmentType"), experience_text=g("yearsOfExperience"), seniority=None,
                department=g("department"), board=t.lower(), raw={"id": pid, "schedule": g("schedule")},
            ))
        return out


# ------------------------------------------------------------------------------- Workable
class Workable(ATSConnector):
    ats = "workable"
    detail_limit = 30
    info = SourceInfo(
        id="workable", name="Workable", category="ats", access_method="Public careers-site API (apply.workable.com/api)",
        website="https://www.workable.com", description="Career pages hosted on Workable (apply.workable.com/<company>).",
        config_fields=[{"key": "boards", "label": "Account names", "type": "boards", "help": "e.g. 'acme' from apply.workable.com/acme"}],
        verified_live="2026-12-22", min_interval_minutes=180,
    )

    async def fetch_board(self, ctx, board, listed):
        t = board["token"]
        out = []
        token = None
        pages = 0
        details = 0
        all_ids: set[str] = set()
        while pages < 10:
            payload = {"query": "", "location": [], "department": [], "worktype": [], "remote": []}
            if token:
                payload["token"] = token
            data = await ctx.http.post_json(f"https://apply.workable.com/api/v3/accounts/{t}/jobs", payload)
            for j in data.get("results", []):
                all_ids.add(f"{t}:{j.get('shortcode')}")
                title = j.get("title") or ""
                if not ctx.relevant(title):
                    continue
                sc = j.get("shortcode")
                loc = j.get("location") or {}
                desc = None
                if details < self.detail_limit:
                    try:
                        d = await ctx.http.get_json(f"https://apply.workable.com/api/v2/accounts/{t}/jobs/{sc}")
                        desc = "\n\n".join(html_to_text(d.get(k)) for k in ("description", "requirements", "benefits") if d.get(k))
                        details += 1
                    except FetchError:
                        pass
                wp = (j.get("workplace") or "").lower()
                out.append(RawJob(
                    source=self.info.id, source_job_id=f"{t}:{sc}", title=title, url=f"https://apply.workable.com/{t}/j/{sc}/",
                    apply_url=f"https://apply.workable.com/{t}/j/{sc}/apply/", company=board.get("name") or t,
                    location=", ".join(x for x in [loc.get("city"), loc.get("region"), loc.get("country")] if x),
                    work_mode="remote" if j.get("remote") or wp == "remote" else {"hybrid": "hybrid", "on_site": "onsite"}.get(wp),
                    description=desc, posted_at=j.get("published"), employment_type=j.get("type"),
                    department=", ".join(j.get("department") or []) if isinstance(j.get("department"), list) else j.get("department"),
                    board=t.lower(), completeness="full" if desc else "partial", raw={"shortcode": sc},
                ))
            token = data.get("nextPage")
            pages += 1
            if not token:
                listed.update(all_ids)  # only complete when pagination finished
                break
            await asyncio.sleep(0)
        return out


ATS_CONNECTORS = [Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee, Personio, Workable]
