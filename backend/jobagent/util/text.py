"""Text helpers: HTML to text, whitespace, dates."""
from __future__ import annotations

import html
import re
import unicodedata
from datetime import datetime, timezone

from bs4 import BeautifulSoup

_WS = re.compile(r"[ \t\r\f\v]+")
_MULTI_NL = re.compile(r"\n{3,}")
_BLOCK_TAGS = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article"}


def html_to_text(raw: str | None) -> str:
    """Convert (possibly double-escaped) HTML into readable plain text with line breaks."""
    if not raw:
        return ""
    s = raw
    # Some feeds (Arbeitnow, Greenhouse) ship HTML-escaped HTML.
    if "&lt;" in s and "<" not in s[:200]:
        s = html.unescape(s)
    if "<" not in s:
        return normalize_ws(html.unescape(s))
    soup = BeautifulSoup(s, "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    for li in soup.find_all("li"):
        li.insert_before("\n• ")
    for t in soup.find_all(_BLOCK_TAGS):
        t.insert_after("\n")
    text = soup.get_text()
    return normalize_ws(html.unescape(text))


def normalize_ws(s: str) -> str:
    lines = [_WS.sub(" ", ln).strip() for ln in s.replace(" ", " ").splitlines()]
    out = "\n".join(lines)
    return _MULTI_NL.sub("\n\n", out).strip()


def fold(s: str) -> str:
    """Lowercase + strip accents (München -> munchen)."""
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def truncate(s: str | None, n: int) -> str:
    if not s:
        return ""
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def parse_date(value) -> str | None:
    """Best-effort conversion of feed dates (epoch, ISO, RFC822) to ISO-8601 UTC."""
    if value is None or value == "":
        return None
    try:
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
            v = float(value)
            if v > 1e12:  # milliseconds
                v /= 1000
            return datetime.fromtimestamp(v, tz=timezone.utc).replace(microsecond=0).isoformat()
        s = str(value).strip()
        if _ISO_RE.match(s):
            s2 = s.replace("Z", "+00:00")
            try:
                dt = datetime.fromisoformat(s2)
            except ValueError:
                dt = datetime.fromisoformat(s2[:10])
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()
        from email.utils import parsedate_to_datetime

        dt = parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def iso_to_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None
