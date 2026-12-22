"""Company intelligence from official/primary sources only.

Sources, in priority order:
1. The company's official website (robots.txt respected): about text, schema.org Organization,
   careers page, ATS detection, public recruitment e-mail addresses.
2. Wikidata (free, public API): official website, industry, headquarters, employee count,
   LinkedIn company page id — accepted only on an exact name match with a company-type entity.
3. Data that came with the job listings (ATS/company name, logo).

Every stored fact records its source URL and check date. Nothing is invented: unknown
fields stay empty and are shown as "not found".
"""
from __future__ import annotations

import logging
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from ..db import Database, dumps, loads, utcnow
from ..dedup.normalize import company_key, domain_of
from ..util.http import FetchError, Http
from ..util.text import iso_to_dt, normalize_ws
from .contacts import GENERIC_BAD, HR_LOCALPART, domain_matches, save_contact

log = logging.getLogger(__name__)

NON_COMPANY_DOMAINS = (
    "greenhouse.io", "lever.co", "ashbyhq.com", "smartrecruiters.com", "recruitee.com", "personio.de", "personio.com", "workable.com",
    "linkedin.com", "indeed.com", "naukri.com", "glassdoor.com", "remotive.com", "remoteok.com", "arbeitnow.com", "jobicy.com",
    "himalayas.app", "weworkremotely.com", "ycombinator.com", "reddit.com", "google.com", "bit.ly", "adzuna.com", "jooble.org",
    "wellfound.com", "angel.co", "foundit.in", "instahyre.com", "cutshort.io", "hirist.tech", "workday.com", "myworkdayjobs.com",
    "icims.com", "taleo.net", "bamboohr.com", "breezy.hr", "jobvite.com", "github.com", "medium.com", "notion.site", "forms.gle",
    "docs.google.com", "typeform.com", "twitter.com", "x.com", "facebook.com", "instagram.com", "youtube.com", "wikipedia.org",
)
BUSINESS_TYPES = {"Q4830453", "Q6881511", "Q891723", "Q783794", "Q43229", "Q1058914", "Q167037", "Q18388277", "Q2085381",
                  "Q210167", "Q1589009", "Q658255", "Q166280", "Q1137109", "Q15911314", "Q17377208", "Q219577", "Q507619"}
CAREERS_LINK = re.compile(r"\b(careers?|jobs|join (?:us|our team)|work with us|we(?:'re| are) hiring|open positions|vacancies)\b", re.I)


def is_company_domain(domain: str | None) -> bool:
    if not domain:
        return False
    return not any(domain == d or domain.endswith("." + d) for d in NON_COMPANY_DOMAINS)


class CompanyResearcher:
    def __init__(self, db: Database, http: Http):
        self.db = db
        self.http = http

    def _fact(self, facts: list, field: str, value, source: str, url: str | None, now: str) -> None:
        if value in (None, "", []):
            return
        facts[:] = [f for f in facts if not (f["field"] == field and f.get("source") == source)]
        facts.append({"field": field, "value": value, "source": source, "source_url": url, "checked_at": now})

    async def research(self, company_id: int, force: bool = False) -> dict:
        c = self.db.one("SELECT * FROM companies WHERE id = ?", (company_id,))
        if not c:
            raise ValueError("company not found")
        if not force and c.get("last_checked_at"):
            last = iso_to_dt(c["last_checked_at"])
            from datetime import datetime, timedelta, timezone

            if last and datetime.now(timezone.utc) - last < timedelta(days=30):
                return c
        now = utcnow()
        facts: list = loads(c.get("facts_json"), []) or []
        upd: dict = {}
        notes: list[str] = []

        website = c.get("website") if is_company_domain(domain_of(c.get("website"))) else None
        # 1. Wikidata
        wd = None
        try:
            wd = await self._wikidata(c["name"], domain_of(website) if website else None)
        except FetchError as e:
            notes.append(f"Wikidata unavailable: {e}")
        if wd:
            src = f"https://www.wikidata.org/wiki/{wd['id']}"
            for field in ("industry", "headquarters", "size", "about"):
                if wd.get(field) and not c.get(field):
                    upd[field] = wd[field]
                self._fact(facts, field, wd.get(field), "wikidata", src, now)
            if wd.get("website") and not website:
                website = wd["website"]
                self._fact(facts, "website", website, "wikidata", src, now)
            if wd.get("linkedin_url"):
                upd["linkedin_url"] = c.get("linkedin_url") or wd["linkedin_url"]
                self._fact(facts, "linkedin_url", wd["linkedin_url"], "wikidata", src, now)
        # 2. Official website
        if website:
            upd["website"] = website
            upd["domain"] = domain_of(website)
            try:
                site = await self._website(website, c["id"])
                for field in ("about", "headquarters", "linkedin_url", "careers_url", "size", "logo_url"):
                    if site.get(field):
                        if field in ("about", "careers_url", "linkedin_url") or not upd.get(field) and not c.get(field):
                            upd[field] = site[field]
                        self._fact(facts, field, site[field], "official website", site.get("url"), now)
                if site.get("ats") and not c.get("ats_type"):
                    upd["ats_type"], upd["ats_token"] = site["ats"]
                    self._fact(facts, "ats", f"{site['ats'][0]}:{site['ats'][1]}", "official careers page", site.get("careers_url"), now)
                if site.get("locations"):
                    upd["locations_json"] = dumps(site["locations"])
            except FetchError as e:
                notes.append(f"Official website not readable: {e}")
        else:
            notes.append("Official website not found")
        upd.update(facts_json=dumps(facts), last_checked_at=now, updated_at=now,
                   research_status="done" if website or wd else "partial")
        self.db.update("companies", company_id, upd)
        out = self.db.one("SELECT * FROM companies WHERE id = ?", (company_id,))
        out["research_notes"] = notes
        return out

    # ------------------------------------------------------------------------------
    async def _wikidata(self, name: str, domain: str | None) -> dict | None:
        api = "https://www.wikidata.org/w/api.php"
        data = await self.http.get_json(api, params={"action": "wbsearchentities", "search": name, "language": "en",
                                                     "type": "item", "limit": 5, "format": "json"})
        key = company_key(name)
        cands = [h["id"] for h in data.get("search", []) if company_key(h.get("label") or "") == key]
        if not cands:
            return None
        ents = await self.http.get_json(api, params={"action": "wbgetentities", "ids": "|".join(cands), "props": "claims|descriptions|labels",
                                                     "languages": "en", "format": "json"})
        for qid in cands:
            e = (ents.get("entities") or {}).get(qid) or {}
            claims = e.get("claims") or {}

            def vals(p):
                out = []
                for cl in claims.get(p, []):
                    dv = ((cl.get("mainsnak") or {}).get("datavalue") or {}).get("value")
                    if dv is not None:
                        out.append(dv)
                return out

            types = {v.get("id") for v in vals("P31") if isinstance(v, dict)}
            sites = [v for v in vals("P856") if isinstance(v, str)]
            if domain and sites and not any(domain_matches(domain_of(s) or "", domain) or domain_matches(domain, domain_of(s) or "") for s in sites):
                continue
            if not (types & BUSINESS_TYPES) and not (domain and sites):
                continue
            ref_ids = [v["id"] for p in ("P452", "P159") for v in vals(p) if isinstance(v, dict) and v.get("id")]
            labels = {}
            if ref_ids:
                lab = await self.http.get_json(api, params={"action": "wbgetentities", "ids": "|".join(ref_ids[:20]), "props": "labels",
                                                            "languages": "en", "format": "json"})
                labels = {k: ((v.get("labels") or {}).get("en") or {}).get("value") for k, v in (lab.get("entities") or {}).items()}
            emp = vals("P1128")
            size = None
            if emp and isinstance(emp[-1], dict):
                try:
                    size = f"{int(float(emp[-1]['amount'])):,} employees (Wikidata)"
                except (KeyError, ValueError):
                    size = None
            li = [v for v in vals("P4264") if isinstance(v, str)]
            return {
                "id": qid, "website": sites[0] if sites else None,
                "industry": ", ".join(x for x in (labels.get(v["id"]) for v in vals("P452") if isinstance(v, dict)) if x) or None,
                "headquarters": next((labels.get(v["id"]) for v in vals("P159") if isinstance(v, dict) and labels.get(v["id"])), None),
                "size": size, "about": ((e.get("descriptions") or {}).get("en") or {}).get("value"),
                "linkedin_url": f"https://www.linkedin.com/company/{li[0]}/" if li else None,
            }
        return None

    async def _website(self, website: str, company_id: int) -> dict:
        from ..connectors.search import detect_ats

        out: dict = {}
        r = await self.http.fetch_page(website)
        if r.status_code >= 400:
            raise FetchError(f"HTTP {r.status_code}", "http", r.status_code)
        out["url"] = str(r.url)
        official = domain_of(str(r.url))
        soup = BeautifulSoup(r.text, "html.parser")
        for attr in ({"name": "description"}, {"property": "og:description"}):
            m = soup.find("meta", attrs=attr)
            if m and m.get("content"):
                out["about"] = normalize_ws(m["content"])[:1000]
                break
        import json

        for tag in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(tag.string or "")
            except ValueError:
                continue
            for d in data if isinstance(data, list) else [data]:
                if isinstance(d, dict) and d.get("@type") in ("Organization", "Corporation", "LocalBusiness"):
                    addr = d.get("address") or {}
                    if isinstance(addr, dict):
                        hq = ", ".join(x for x in [addr.get("addressLocality"), addr.get("addressCountry") if isinstance(addr.get("addressCountry"), str) else None] if x)
                        out["headquarters"] = out.get("headquarters") or hq or None
                    same = d.get("sameAs") or []
                    for s in same if isinstance(same, list) else [same]:
                        if isinstance(s, str) and "linkedin.com/company/" in s:
                            out["linkedin_url"] = s
                    if isinstance(d.get("logo"), str):
                        out["logo_url"] = d["logo"]
                    ne = d.get("numberOfEmployees")
                    if isinstance(ne, dict) and ne.get("value"):
                        out["size"] = f"{ne['value']} employees (company website)"
        careers = None
        for a in soup.find_all("a", href=True):
            href = urljoin(str(r.url), a["href"])
            if "linkedin.com/company/" in href and not out.get("linkedin_url"):
                out["linkedin_url"] = href.split("?")[0]
            if careers is None and (CAREERS_LINK.search(a.get_text(" ", strip=True)) or re.search(r"/(careers?|jobs)(/|$)", urlsplit(href).path)):
                careers = href
        pages = [(str(r.url), r.text)]
        if careers:
            out["careers_url"] = careers
            det = detect_ats(careers)
            if det:
                out["ats"] = det
            else:
                try:
                    cr = await self.http.fetch_page(careers)
                    if cr.status_code < 400:
                        pages.append((str(cr.url), cr.text))
                        det = detect_ats(str(cr.url))
                        if not det:
                            for m in re.finditer(r"https?://[^\s\"'<>]+", cr.text[:400000]):
                                det = detect_ats(m.group(0))
                                if det:
                                    break
                        if det:
                            out["ats"] = det
                except FetchError:
                    pass
        # public recruitment e-mails on official pages
        now = utcnow()
        for url, html_text in pages:
            found = set(re.findall(r"mailto:([^\"'?\s>]+)", html_text, re.I))
            found |= set(re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}", BeautifulSoup(html_text, "html.parser").get_text(" ")))
            for e in found:
                e = e.strip().lower()
                local = e.split("@")[0]
                if GENERIC_BAD.match(e) or not HR_LOCALPART.match(local):
                    continue
                ver = "verified" if domain_matches(e, official) else "unverified"
                save_contact(self.db, company_id=company_id, job_id=None, name=None, designation="Recruitment inbox (official website)",
                             email=e, phone=None, linkedin_url=None, source_url=url, source="company_website", verification=ver, now=now)
        return out


def candidate_website(job: dict, sources: list[dict]) -> str | None:
    """A company website hint from job data, excluding job boards / ATS domains."""
    for u in [job.get("apply_url")] + [s.get("apply_url") for s in sources] + [s.get("url") for s in sources]:
        d = domain_of(u)
        if d and is_company_domain(d):
            parts = d.split(".")
            root = ".".join(parts[-3:]) if len(parts) > 2 and parts[-2] in ("co", "com", "org", "net") else ".".join(parts[-2:])
            return f"https://{root}"
    return None
