"""Normalisation primitives used for duplicate detection."""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from ..util.text import fold

# Query parameters that never identify a job.
TRACKING_PARAMS = {
    "ref", "refid", "ref_src", "referrer", "source", "src", "trk", "trkinfo", "trackingid", "tracking_id", "lipi",
    "fbclid", "gclid", "dclid", "msclkid", "yclid", "mc_cid", "mc_eid", "igshid", "si", "_hsenc", "_hsmi",
    "utm", "campaign", "cmp", "originalsubdomain", "position", "pagenum", "currentjobid", "eBP", "ebp", "from",
    "alert", "alertid", "jobalert", "sid", "sessionid", "session", "share", "shared", "via", "lever-source",
    "lever-origin", "gh_src", "board", "t", "tk", "vjk", "rcm", "rc", "feed", "spm", "redirect", "_ga", "_gl",
}
TRACKING_PREFIXES = ("utm_", "mc_", "hsa_", "pk_", "_hs", "trk_", "ga_")
# Parameters that DO identify a job and must be kept.
IDENTITY_PARAMS = {"gh_jid", "jk", "jobid", "job_id", "id", "currentjobid_keep", "jid", "pid", "posting_id", "req", "reqid", "jobreq"}


def url_key(url: str | None) -> str | None:
    """Canonical comparable form of a URL (scheme-less, lowercase host, no tracking, sorted query)."""
    if not url:
        return None
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if not host:
        return None
    for prefix in ("www.", "m.", "mobile.", "in.", "uk.", "de.", "ca.", "au."):
        if host.startswith(prefix) and host.count(".") >= 2 and _strip_ok(host, prefix):
            host = host[len(prefix):]
            break
    path = re.sub(r"/{2,}", "/", parts.path or "/")
    # LinkedIn: /jobs/view/<slug>-<id>/ and /comm/jobs/view/<id> -> /jobs/view/<id>
    if host.endswith("linkedin.com"):
        host = "linkedin.com"
        m = re.search(r"/jobs/view/(?:[^/]*?-)?(\d{6,})", path)
        if m:
            return f"linkedin.com/jobs/view/{m.group(1)}"
        q = dict(parse_qsl(parts.query))
        if "currentJobId" in q and q["currentJobId"].isdigit():
            return f"linkedin.com/jobs/view/{q['currentJobId']}"
        m = re.search(r"(urn:li:activity:\d+|activity-(\d+))", path)
        if m:
            act = m.group(2) or m.group(1).split(":")[-1]
            return f"linkedin.com/activity/{act}"
    if host.endswith("indeed.com"):
        q = dict(parse_qsl(parts.query))
        if q.get("jk"):
            return f"indeed.com/viewjob?jk={q['jk']}"
    path = path.rstrip("/") or "/"
    kept = []
    for k, v in parse_qsl(parts.query, keep_blank_values=False):
        kl = k.lower()
        if kl in IDENTITY_PARAMS:
            kept.append((kl, v))
            continue
        if kl in TRACKING_PARAMS or kl.startswith(TRACKING_PREFIXES):
            continue
        kept.append((kl, v))
    kept.sort()
    q = urlencode(kept)
    return f"{host}{path}" + (f"?{q}" if q else "")


def _strip_ok(host: str, prefix: str) -> bool:
    # don't strip country prefixes from hosts like "in.gov"
    return not (prefix in ("in.", "uk.", "de.", "ca.", "au.") and host.count(".") < 2)


def clean_url(url: str | None) -> str | None:
    """User-facing URL with tracking parameters removed (keeps scheme, path, identity params)."""
    if not url:
        return None
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url
    if parts.scheme not in ("http", "https"):
        return None
    kept = [(k, v) for k, v in parse_qsl(parts.query) if not (k.lower() in TRACKING_PARAMS or k.lower().startswith(TRACKING_PREFIXES)) or k.lower() in IDENTITY_PARAMS]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(kept), ""))


def domain_of(url: str | None) -> str | None:
    if not url:
        return None
    try:
        host = (urlsplit(url if "://" in url else f"https://{url}").hostname or "").lower()
    except ValueError:
        return None
    if host.startswith("www."):
        host = host[4:]
    return host or None


# --------------------------------------------------------------------------- company

_COMPANY_SUFFIX = re.compile(
    r"\b(incorporated|inc|llc|l\.l\.c|ltd|limited|pvt|private|plc|gmbh|ag|sa|s\.a|sas|bv|b\.v|nv|oy|ab|as|aps|srl|spa|kg|co|corp|corporation|company|technologies|technology|tech|labs|solutions|software|group|holdings|india|global|international)\b\.?",
    re.I,
)


def company_key(name: str | None) -> str | None:
    if not name:
        return None
    s = fold(name)
    s = re.sub(r"\(.*?\)", " ", s)
    s = s.replace("&", " and ")
    s = re.sub(r"[^\w\s]", " ", s)
    words = s.split()
    # remove legal suffixes but never strip everything
    core = [w for w in words if not _COMPANY_SUFFIX.fullmatch(w)]
    if not core:
        core = words
    key = "".join(core)
    return key or None


# ----------------------------------------------------------------------------- title

_TITLE_ABBR = {
    "sr": "senior", "snr": "senior", "jr": "junior", "jnr": "junior", "eng": "engineer", "engr": "engineer",
    "dev": "developer", "mgr": "manager", "assoc": "associate", "exec": "executive", "fe": "frontend",
    "be": "backend", "swe": "software engineer", "sde": "software engineer", "qa": "qa", "ui": "ui", "ux": "ux",
    "fullstack": "full stack", "frontend": "frontend", "backend": "backend", "reactjs": "react", "nodejs": "node",
    "devops": "devops", "intl": "international", "mktg": "marketing", "hr": "hr", "ops": "operations",
}
_TITLE_NOISE = re.compile(
    r"\b(m/f/d|m/w/d|f/m/d|w/m/d|h/f|f/h|all genders?|remote|hybrid|on-?site|urgent|hiring|immediate joiners?|wfh|work from home|full[- ]time|part[- ]time|contract|permanent|temporary|freelance|job|opening|vacancy|position)\b",
    re.I,
)


def title_key(title: str | None) -> str:
    if not title:
        return ""
    s = fold(title)
    s = re.sub(r"\(.*?\)|\[.*?\]", " ", s)
    s = s.replace("front-end", "frontend").replace("front end", "frontend").replace("back-end", "backend").replace("back end", "backend")
    s = s.replace("full-stack", "full stack")
    s = re.sub(r"\b(react|node|vue|next|nest|angular|express)\s*\.?\s*js\b", r"\1", s)
    s = _TITLE_NOISE.sub(" ", s)
    s = re.sub(r"[^\w\s+#/]", " ", s)
    words = []
    for w in s.split():
        words.extend(_TITLE_ABBR.get(w, w).split())
    # drop trailing location-like fragments after separators already removed; collapse
    return " ".join(words)


SENIORITY_WORDS = {"intern": 0, "trainee": 0, "junior": 1, "associate": 1, "graduate": 1, "entry": 1, "mid": 2,
                   "senior": 3, "lead": 4, "staff": 4, "principal": 5, "head": 6, "director": 6, "vp": 7}


def title_seniority(tkey: str) -> int | None:
    for w in tkey.split():
        if w in SENIORITY_WORDS:
            return SENIORITY_WORDS[w]
    m = re.search(r"\b(i|ii|iii|iv|1|2|3|4)\s*$", tkey)
    if m:
        return {"i": 1, "1": 1, "ii": 2, "2": 2, "iii": 3, "3": 3, "iv": 4, "4": 4}[m.group(1)]
    return None


# -------------------------------------------------------------------------- location

COUNTRY_ALIASES = {
    "india": "IN", "in": "IN", "bharat": "IN",
    "united states": "US", "usa": "US", "us": "US", "u.s.": "US", "united states of america": "US", "america": "US",
    "united kingdom": "GB", "uk": "GB", "gb": "GB", "england": "GB", "great britain": "GB", "scotland": "GB", "wales": "GB",
    "germany": "DE", "deutschland": "DE", "de": "DE",
    "netherlands": "NL", "the netherlands": "NL", "holland": "NL", "nl": "NL",
    "canada": "CA", "ca": "CA", "australia": "AU", "au": "AU",
    "united arab emirates": "AE", "uae": "AE", "ae": "AE",
    "france": "FR", "spain": "ES", "portugal": "PT", "italy": "IT", "ireland": "IE", "poland": "PL", "sweden": "SE",
    "norway": "NO", "denmark": "DK", "finland": "FI", "switzerland": "CH", "austria": "AT", "belgium": "BE",
    "singapore": "SG", "japan": "JP", "china": "CN", "hong kong": "HK", "brazil": "BR", "mexico": "MX",
    "argentina": "AR", "new zealand": "NZ", "south africa": "ZA", "israel": "IL", "saudi arabia": "SA", "qatar": "QA",
    "philippines": "PH", "indonesia": "ID", "malaysia": "MY", "vietnam": "VN", "pakistan": "PK", "bangladesh": "BD",
    "sri lanka": "LK", "nepal": "NP", "egypt": "EG", "nigeria": "NG", "kenya": "KE", "romania": "RO", "czechia": "CZ",
    "czech republic": "CZ", "hungary": "HU", "greece": "GR", "turkey": "TR", "ukraine": "UA", "estonia": "EE",
    "lithuania": "LT", "latvia": "LV", "luxembourg": "LU", "colombia": "CO", "chile": "CL", "peru": "PE",
    "south korea": "KR", "korea": "KR", "taiwan": "TW", "thailand": "TH",
}

CITY_COUNTRY = {
    "bangalore": "IN", "bengaluru": "IN", "mumbai": "IN", "delhi": "IN", "new delhi": "IN", "gurgaon": "IN", "gurugram": "IN",
    "noida": "IN", "hyderabad": "IN", "pune": "IN", "chennai": "IN", "kolkata": "IN", "ahmedabad": "IN", "jaipur": "IN",
    "kochi": "IN", "chandigarh": "IN", "indore": "IN", "coimbatore": "IN", "trivandrum": "IN", "thiruvananthapuram": "IN",
    "lucknow": "IN", "nagpur": "IN", "surat": "IN", "vadodara": "IN", "bhubaneswar": "IN", "visakhapatnam": "IN", "mysore": "IN",
    "mangalore": "IN", "thane": "IN", "navi mumbai": "IN", "mohali": "IN", "bhopal": "IN", "patna": "IN", "guwahati": "IN",
    "ranchi": "IN", "dehradun": "IN", "madurai": "IN", "nashik": "IN", "raipur": "IN", "vijayawada": "IN", "ludhiana": "IN",
    "kanpur": "IN", "faridabad": "IN", "ghaziabad": "IN", "greater noida": "IN", "goa": "IN", "panaji": "IN", "puducherry": "IN",
    "tiruchirappalli": "IN", "jodhpur": "IN", "udaipur": "IN", "amritsar": "IN", "jammu": "IN", "srinagar": "IN", "kozhikode": "IN",
    "thrissur": "IN", "hubli": "IN", "belgaum": "IN", "aurangabad": "IN", "rajkot": "IN", "gandhinagar": "IN", "manipal": "IN",
    "london": "GB", "manchester": "GB", "edinburgh": "GB", "birmingham": "GB", "cambridge": "GB", "bristol": "GB",
    "berlin": "DE", "munich": "DE", "munchen": "DE", "hamburg": "DE", "frankfurt": "DE", "cologne": "DE", "koln": "DE", "stuttgart": "DE", "dusseldorf": "DE",
    "amsterdam": "NL", "rotterdam": "NL", "utrecht": "NL", "eindhoven": "NL", "the hague": "NL",
    "new york": "US", "nyc": "US", "san francisco": "US", "seattle": "US", "austin": "US", "boston": "US", "chicago": "US",
    "los angeles": "US", "denver": "US", "atlanta": "US", "miami": "US", "washington": "US", "palo alto": "US", "mountain view": "US",
    "toronto": "CA", "vancouver": "CA", "montreal": "CA", "ottawa": "CA", "calgary": "CA",
    "sydney": "AU", "melbourne": "AU", "brisbane": "AU", "perth": "AU",
    "dubai": "AE", "abu dhabi": "AE", "sharjah": "AE",
    "paris": "FR", "madrid": "ES", "barcelona": "ES", "lisbon": "PT", "dublin": "IE", "warsaw": "PL", "stockholm": "SE",
    "copenhagen": "DK", "oslo": "NO", "helsinki": "FI", "zurich": "CH", "vienna": "AT", "brussels": "BE", "prague": "CZ",
    "singapore": "SG", "tokyo": "JP", "tel aviv": "IL",
}
US_STATES = {"al", "ak", "az", "ar", "ca", "co", "ct", "de", "fl", "ga", "hi", "id", "il", "in", "ia", "ks", "ky", "la", "me",
             "md", "ma", "mi", "mn", "ms", "mo", "mt", "ne", "nv", "nh", "nj", "nm", "ny", "nc", "nd", "oh", "ok", "or",
             "pa", "ri", "sc", "sd", "tn", "tx", "ut", "vt", "va", "wa", "wv", "wi", "wy", "dc"}
CITY_ALIASES = {"bengaluru": "bangalore", "bangalore urban": "bangalore", "bengaluru urban": "bangalore", "blr": "bangalore",
                "gurugram": "gurgaon", "new delhi": "delhi", "delhi ncr": "delhi", "ncr": "delhi", "munchen": "munich", "koln": "cologne",
                "nyc": "new york", "new york city": "new york", "sf": "san francisco", "bombay": "mumbai", "mumbai suburban": "mumbai",
                "madras": "chennai", "calcutta": "kolkata", "kolkatta": "kolkata", "thiruvananthapuram": "trivandrum",
                "cochin": "kochi", "ernakulam": "kochi", "vizag": "visakhapatnam", "mysuru": "mysore", "mangaluru": "mangalore",
                "pondicherry": "puducherry", "trichy": "tiruchirappalli", "hyd": "hyderabad", "secunderabad": "hyderabad",
                "baroda": "vadodara", "poona": "pune", "belagavi": "belgaum", "hubballi": "hubli", "calicut": "kozhikode",
                "the hague": "the hague", "den haag": "the hague", "frankfurt am main": "frankfurt", "washington dc": "washington"}


def canonical_city(name: str | None) -> str | None:
    """'Bengaluru' -> 'bangalore', 'Gurugram' -> 'gurgaon' (comparison key, lower-case)."""
    if not name:
        return None
    n = re.sub(r"\s+", " ", fold(name).strip(" .,"))
    return CITY_ALIASES.get(n, n) or None


def city_variants(name: str) -> set[str]:
    """All spellings that refer to the same city, for text search."""
    c = canonical_city(name)
    if not c:
        return set()
    return {c} | {alias for alias, canon in CITY_ALIASES.items() if canon == c}


def country_code(name: str | None) -> str | None:
    if not name:
        return None
    n = fold(name).strip(" .,")
    if len(n) == 2 and n.upper() in set(COUNTRY_ALIASES.values()):
        return n.upper()
    return COUNTRY_ALIASES.get(n)


def country_names(code: str) -> set[str]:
    return {n for n, c in COUNTRY_ALIASES.items() if c == code and len(n) > 3}


def parse_location(text: str | None) -> dict:
    """-> {city, country, remote, key}. key is a comparable token for dedup."""
    out = {"city": None, "country": None, "remote": False, "key": ""}
    if not text:
        return out
    raw = fold(text)
    out["remote"] = bool(re.search(r"\b(remote|anywhere|worldwide|work from home|distributed)\b", raw))
    parts = [p.strip(" .") for p in re.split(r"[,/|;•\-–()]+", raw) if p.strip(" .")]
    if out["remote"] and len(parts) > 4:
        # "Remote (Afghanistan, Albania, …)": an eligibility list, not a place of work
        out["key"] = "remote"
        return out
    for p in parts:
        p2 = re.sub(r"\b(remote|hybrid|on-?site|office|area|metropolitan|greater|region|only|based|in)\b", " ", p).strip()
        p2 = re.sub(r"\s+", " ", p2)
        if not p2:
            continue
        city = CITY_ALIASES.get(p2, p2)
        if out["city"] is None and city in CITY_COUNTRY:
            out["city"] = city
            out["country"] = out["country"] or CITY_COUNTRY[city]
            continue
        if len(p2) == 2 and out["country"]:
            continue  # "San Francisco, CA" / "Pune, MH": region code after a known city
        if p2 in COUNTRY_ALIASES and (len(p2) > 2 or out["remote"] or p is parts[-1]):  # "Remote (US)", "Berlin, DE"
            out["country"] = COUNTRY_ALIASES[p2]
            continue
        if p2 in US_STATES and len(parts) > 1:
            out["country"] = out["country"] or "US"
            continue
        if out["city"] is None and len(p2) <= 30 and not p2.isdigit() and p2 not in ("remote",):
            # unknown city name: keep as-is (still comparable)
            if not any(ch.isdigit() for ch in p2):
                out["city"] = city
    out["key"] = "|".join(x for x in [out["city"] or "", out["country"] or "", "remote" if out["remote"] else ""] if x)
    return out


def locations_compatible(a: dict, b: dict) -> float | None:
    """1.0 same, 0.0 conflicting, None unknown. Both remote counts as compatible."""
    if not a.get("key") or not b.get("key"):
        return None
    if a.get("city") and b.get("city"):
        if a["city"] == b["city"]:
            return 1.0
        return 0.0
    if a.get("country") and b.get("country") and a["country"] != b["country"]:
        return 0.0
    if a.get("remote") and b.get("remote"):
        return 1.0
    return 0.7
