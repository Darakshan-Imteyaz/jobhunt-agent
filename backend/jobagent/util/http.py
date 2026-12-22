"""Polite, resilient HTTP client shared by all connectors.

* global concurrency limit (default 4 requests in flight) — friendly to 8 GB machines and to sites
* per-host minimum interval between requests
* retries with exponential backoff + jitter for timeouts / 429 / 5xx, honouring Retry-After
* robots.txt enforcement for page fetches (``fetch_page``); documented JSON APIs/feeds use ``get``
* pause support: background work waits while the user has paused operations
* response size cap
"""
from __future__ import annotations

import asyncio
import logging
import random
import time
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from .. import USER_AGENT

log = logging.getLogger(__name__)

MAX_BYTES = 20 * 1024 * 1024


class FetchError(Exception):
    def __init__(self, message: str, kind: str = "error", status: int | None = None):
        super().__init__(message)
        self.kind = kind          # timeout | blocked | not_found | http | robots | network | too_large | auth
        self.status = status


class RateLimited(FetchError):
    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message, "rate_limited", 429)
        self.retry_after = retry_after


class Http:
    def __init__(self, max_concurrency: int = 4, per_host_interval: float = 1.0, timeout: float = 25.0,
                 retries: int = 3, transport: httpx.AsyncBaseTransport | None = None):
        self._sem = asyncio.Semaphore(max_concurrency)
        self._host_locks: dict[str, asyncio.Lock] = {}
        self._host_last: dict[str, float] = {}
        self.per_host_interval = per_host_interval
        self.host_intervals: dict[str, float] = {}
        self.retries = retries
        self._robots: dict[str, tuple[float, RobotFileParser | None]] = {}
        self.resume_event = asyncio.Event()
        self.resume_event.set()
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=10.0), follow_redirects=True,
            headers={"User-Agent": USER_AGENT, "Accept-Language": "en;q=0.9,*;q=0.5"},
            limits=httpx.Limits(max_connections=8, max_keepalive_connections=4), transport=transport,
        )

    async def aclose(self) -> None:
        await self.client.aclose()

    def pause(self) -> None:
        self.resume_event.clear()

    def resume(self) -> None:
        self.resume_event.set()

    @property
    def paused(self) -> bool:
        return not self.resume_event.is_set()

    async def _wait_host(self, host: str) -> None:
        lock = self._host_locks.setdefault(host, asyncio.Lock())
        async with lock:
            interval = self.host_intervals.get(host, self.per_host_interval)
            wait = self._host_last.get(host, 0) + interval - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self._host_last[host] = time.monotonic()

    async def request(self, method: str, url: str, *, retries: int | None = None, **kw) -> httpx.Response:
        host = urlsplit(url).hostname or ""
        attempts = (self.retries if retries is None else retries) + 1
        last_exc: Exception | None = None
        for attempt in range(attempts):
            await self.resume_event.wait()
            await self._wait_host(host)
            try:
                async with self._sem:
                    resp = await self.client.request(method, url, **kw)
            except httpx.TimeoutException as e:
                last_exc = FetchError(f"timeout contacting {host}", "timeout")
            except httpx.TransportError as e:
                last_exc = FetchError(f"network error contacting {host}: {e.__class__.__name__}", "network")
            else:
                if len(resp.content) > MAX_BYTES:
                    raise FetchError(f"response from {host} too large", "too_large", resp.status_code)
                if resp.status_code == 429:
                    ra = _retry_after(resp)
                    last_exc = RateLimited(f"{host} rate-limited the request", ra)
                    if attempt < attempts - 1:
                        await asyncio.sleep(min(ra or (2 ** attempt * 2), 60))
                        continue
                    raise last_exc
                if resp.status_code >= 500:
                    last_exc = FetchError(f"{host} returned HTTP {resp.status_code}", "http", resp.status_code)
                else:
                    return resp
            if attempt < attempts - 1:
                await asyncio.sleep(min(2 ** attempt + random.random(), 30))
        assert last_exc is not None
        raise last_exc

    async def get(self, url: str, **kw) -> httpx.Response:
        return await self.request("GET", url, **kw)

    async def get_json(self, url: str, **kw):
        r = await self.get(url, **kw)
        _raise_for_status(r)
        try:
            return r.json()
        except ValueError as e:
            raise FetchError(f"invalid JSON from {urlsplit(url).hostname}", "http", r.status_code) from e

    async def post_json(self, url: str, payload: dict, **kw):
        r = await self.request("POST", url, json=payload, **kw)
        _raise_for_status(r)
        try:
            return r.json()
        except ValueError as e:
            raise FetchError(f"invalid JSON from {urlsplit(url).hostname}", "http", r.status_code) from e

    # ---- robots-aware page fetching -----------------------------------------------
    async def allowed_by_robots(self, url: str) -> bool:
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        cached = self._robots.get(base)
        if not cached or time.time() - cached[0] > 6 * 3600:
            rp: RobotFileParser | None = RobotFileParser()
            try:
                r = await self.get(f"{base}/robots.txt", retries=1)
                if r.status_code in (401, 403):
                    rp.parse(["User-agent: *", "Disallow: /"])
                elif r.status_code >= 400:
                    rp = None  # no robots.txt -> allowed
                else:
                    rp.parse(r.text.splitlines())
            except FetchError:
                rp = None
            self._robots[base] = (time.time(), rp)
            cached = self._robots[base]
        rp = cached[1]
        if rp is None:
            return True
        return rp.can_fetch(USER_AGENT.split("/")[0], url) and rp.can_fetch("*", url) if _has_specific(rp) else rp.can_fetch("*", url)

    async def fetch_page(self, url: str, **kw) -> httpx.Response:
        if not await self.allowed_by_robots(url):
            raise FetchError(f"robots.txt of {urlsplit(url).hostname} disallows automated access to this page", "robots")
        return await self.get(url, headers={"Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8"}, **kw)


def _has_specific(rp: RobotFileParser) -> bool:
    return any("jobhuntagent" in (getattr(e, "useragents", None) or [""])[0].lower() for e in getattr(rp, "entries", []))


def _retry_after(resp: httpx.Response) -> float | None:
    v = resp.headers.get("Retry-After")
    if not v:
        return None
    try:
        return float(v)
    except ValueError:
        return None


def _raise_for_status(r: httpx.Response) -> None:
    if r.status_code < 400:
        return
    host = r.request.url.host if r.request else ""
    if r.status_code in (401, 407):
        raise FetchError(f"{host} requires authentication (HTTP {r.status_code})", "auth", r.status_code)
    if r.status_code == 403:
        raise FetchError(f"{host} refused access (HTTP 403)", "blocked", 403)
    if r.status_code in (404, 410):
        raise FetchError(f"{host} returned HTTP {r.status_code} (not found)", "not_found", r.status_code)
    raise FetchError(f"{host} returned HTTP {r.status_code}", "http", r.status_code)
