"""Connector framework. One class per source; each runs inside its own error boundary."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Callable

from ..matching.scorer import title_relevant
from ..models import FetchResult, RawJob
from ..util.http import Http


@dataclass
class SourceInfo:
    id: str
    name: str
    category: str                  # ats | job_board | remote_board | aggregator | community | search | import | restricted
    access_method: str             # e.g. "Official public JSON API"
    website: str
    description: str
    restrictions: str = ""
    attribution: str = ""          # required credit/link-back
    credentials: list[dict] = field(default_factory=list)   # [{key, label, secret, required}]
    config_fields: list[dict] = field(default_factory=list) # [{key, label, type, help}]
    default_enabled: bool = True
    implemented: bool = True       # False = listed for transparency only
    unsupported_reason: str = ""
    scan_mode: str = "scan"        # scan | manual (manual = import-only, not part of scheduled scans)
    verified_live: str = ""        # date endpoint was verified during development
    min_interval_minutes: int = 0  # be gentle with free APIs


@dataclass
class FetchContext:
    http: Http
    roles: list[str]
    prefs: dict
    config: dict
    credentials: dict
    limit: int = 200
    log: Callable[[str], None] = lambda m: None
    cancel: asyncio.Event | None = None
    extra_keywords: list[str] = field(default_factory=list)
    watched_companies: list[dict] = field(default_factory=list)  # [{name, ats_type, ats_token, careers_url}]

    @property
    def cancelled(self) -> bool:
        return bool(self.cancel and self.cancel.is_set())

    def relevant(self, title: str) -> bool:
        return title_relevant(title, self.roles, self.extra_keywords)

    def queries(self, n: int = 6) -> list[str]:
        roles = list(dict.fromkeys(r.strip() for r in self.roles if r.strip()))
        return roles[:n] or ["software engineer"]

    def location_terms(self) -> list[str]:
        locs = self.prefs.get("locations") or {}
        if locs.get("worldwide", True) and not locs.get("countries") and not locs.get("cities"):
            return [""]
        from ..dedup.normalize import COUNTRY_ALIASES

        rev = {}
        for name, code in COUNTRY_ALIASES.items():
            if len(name) > 3:
                rev.setdefault(code, name.title())
        terms = [c for c in locs.get("cities") or []] + [rev.get(c.upper(), c) for c in locs.get("countries") or []]
        return terms or [""]


class Connector:
    info: SourceInfo

    async def fetch(self, ctx: FetchContext) -> FetchResult:  # pragma: no cover - abstract
        raise NotImplementedError

    async def test(self, ctx: FetchContext) -> FetchResult:
        ctx.limit = min(ctx.limit, 20)
        return await self.fetch(ctx)

    def needs_config(self, ctx: FetchContext) -> str | None:
        """Return a human message if required credentials/config are missing."""
        for c in self.info.credentials:
            if c.get("required") and not ctx.credentials.get(c["key"]):
                return f"{self.info.name} needs '{c['label']}' (free registration) — add it in Source Management."
        return None


def keep(ctx: FetchContext, out: list[RawJob], job: RawJob, check_title: bool = True) -> bool:
    """Append if relevant; returns False when the limit is reached."""
    if check_title and not ctx.relevant(job.title):
        return True
    out.append(job)
    return len(out) < ctx.limit
