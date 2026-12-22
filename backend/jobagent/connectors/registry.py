"""Registry of all sources, including restricted portals listed for transparency."""
from __future__ import annotations

from .ats import ATS_CONNECTORS
from .base import Connector, SourceInfo
from .boards import BOARD_CONNECTORS
from .careers import CompanyCareers
from .keyed import KEYED_CONNECTORS
from .search import WebSearch


class InfoOnly(Connector):
    """Not scanned automatically. Either restricted (explained) or an import channel."""

    def __init__(self, info: SourceInfo):
        self.info = info


_ALT = "Use: job-alert e-mail import, paste the job URL/text, or find the same job on the company's career page / ATS."

RESTRICTED = [
    SourceInfo(id="linkedin", name="LinkedIn (direct)", category="restricted", access_method="None — automated access not permitted",
               website="https://www.linkedin.com", implemented=False,
               description="LinkedIn jobs & hiring posts are supported through permitted channels instead (see 'Web search', 'Job-alert e-mails', 'Import').",
               unsupported_reason="robots.txt disallows all automated access (User-agent: * / Disallow: /) and the User Agreement prohibits scraping. "
                                  "No public jobs API is available to individual developers. The app never asks for your LinkedIn password or cookies."),
    SourceInfo(id="naukri", name="Naukri", category="restricted", access_method="None", website="https://www.naukri.com", implemented=False,
               description="India's largest job portal.", unsupported_reason="No public API; terms prohibit automated extraction. " + _ALT),
    SourceInfo(id="indeed", name="Indeed", category="restricted", access_method="None", website="https://www.indeed.com", implemented=False,
               description="Global job portal.", unsupported_reason="Public job-search API and RSS feeds were discontinued; scraping is prohibited and actively blocked. " + _ALT),
    SourceInfo(id="glassdoor", name="Glassdoor", category="restricted", access_method="None", website="https://www.glassdoor.com", implemented=False,
               description="Jobs and company reviews.", unsupported_reason="Partner API closed to new users; login-walled and bot-protected. " + _ALT),
    SourceInfo(id="wellfound", name="Wellfound (AngelList Talent)", category="restricted", access_method="None", website="https://wellfound.com", implemented=False,
               description="Startup jobs.", unsupported_reason="No public API; protected by anti-bot measures. Many Wellfound startups use Greenhouse/Lever/Ashby, which are supported. " + _ALT),
    SourceInfo(id="foundit", name="Foundit (Monster India)", category="restricted", access_method="None", website="https://www.foundit.in", implemented=False,
               description="Job portal (India, SEA, Middle East).", unsupported_reason="No public API. " + _ALT),
    SourceInfo(id="cutshort", name="Cutshort", category="restricted", access_method="None", website="https://cutshort.io", implemented=False,
               description="Tech jobs in India.", unsupported_reason="No public API. " + _ALT),
    SourceInfo(id="instahyre", name="Instahyre", category="restricted", access_method="None", website="https://www.instahyre.com", implemented=False,
               description="Tech jobs in India.", unsupported_reason="No public API; login required. " + _ALT),
    SourceInfo(id="hirist", name="Hirist", category="restricted", access_method="None", website="https://www.hirist.tech", implemented=False,
               description="Tech jobs in India.", unsupported_reason="No public API. " + _ALT),
    SourceInfo(id="themuse", name="The Muse", category="restricted", access_method="Public API (blocked)", website="https://www.themuse.com/developers/api/v2",
               implemented=False, description="US-focused jobs with company profiles.",
               unsupported_reason="The public API returned HTTP 403 to automated requests when verified on 2026-12-22. Will be re-enabled if access is restored."),
]

IMPORT_CHANNELS = [
    SourceInfo(id="email_alerts", name="Job-alert e-mail import", category="import", access_method="Import .eml / .mbox files you export from your mail app",
               website="", scan_mode="manual",
               description="Parses job alerts from LinkedIn, Naukri, Indeed, Glassdoor, Foundit, Instahyre, Wellfound, Cutshort, Hirist and iimjobs. "
                           "Original job links are preserved; descriptions are not available until you open/import the full posting."),
    SourceInfo(id="manual_import", name="Paste URL / text", category="import", access_method="User-provided job or post URL / text",
               website="", scan_mode="manual",
               description="Import any job or hiring post (including LinkedIn posts) by URL and/or pasted text. Pages that allow it are read via schema.org JobPosting data."),
]


def build_connectors() -> dict[str, Connector]:
    out: dict[str, Connector] = {}
    for cls in [*ATS_CONNECTORS, CompanyCareers, *BOARD_CONNECTORS, *KEYED_CONNECTORS, WebSearch]:
        c = cls()
        out[c.info.id] = c
    for info in RESTRICTED + IMPORT_CHANNELS:
        out[info.id] = InfoOnly(info)
    return out
