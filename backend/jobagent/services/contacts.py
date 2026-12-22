"""Public recruiter / HR contact storage and discovery.

Rules (enforced here, the single write path for contacts):
* Never invent or guess an email address — only addresses that literally appear in a
  public source are stored.
* ``verified``        – found on the company's official website AND the email domain
                        matches the official domain.
* ``publicly_listed`` – literally present in a public job listing / hiring post / ATS feed.
* ``unverified``      – found on a third-party page that does not corroborate it.
"""
from __future__ import annotations

import hashlib
import re

from ..db import Database, utcnow
from ..dedup.normalize import domain_of
from ..nlp.extract import extract_emails

HR_LOCALPART = re.compile(r"^(hr|careers?|jobs?|recruit\w*|talent\w*|hiring|people|humanresources|join\w*|apply|work\w*|resume|cv)([._-]\w+)?$", re.I)
GENERIC_BAD = re.compile(r"^(noreply|no-reply|donotreply|privacy|abuse|security|legal|press|media|support|info|sales|billing|webmaster|admin|postmaster)@", re.I)
PERSONAL_DOMAINS = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "live.com", "icloud.com", "proton.me", "protonmail.com",
                    "rediffmail.com", "aol.com", "yandex.com", "mail.com", "gmx.com", "zoho.com"}

VERIFICATION_RANK = {"unverified": 0, "publicly_listed": 1, "verified": 2}


def domain_matches(email_or_host: str, official_domain: str | None) -> bool:
    if not official_domain:
        return False
    host = email_or_host.split("@")[-1].lower()
    od = official_domain.lower()
    return host == od or host.endswith("." + od)


def save_contact(db: Database, *, company_id: int | None, job_id: int | None, name: str | None, designation: str | None,
                 email: str | None, phone: str | None, linkedin_url: str | None, source_url: str, source: str,
                 verification: str, now: str | None = None) -> int | None:
    now = now or utcnow()
    email = (email or "").strip().lower() or None
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,24}", email):
        email = None
    if not (email or linkedin_url or phone or name):
        return None
    if verification not in VERIFICATION_RANK:
        verification = "unverified"
    if verification == "verified":
        # double-check the claim: email must be on the official domain and come from it
        company = db.one("SELECT domain FROM companies WHERE id = ?", (company_id,)) if company_id else None
        od = company and company["domain"]
        if not (email and od and domain_matches(email, od) and domain_matches(domain_of(source_url) or "", od)):
            verification = "publicly_listed"
    ident = email or linkedin_url or f"{name}|{phone}|{source_url}"
    key = hashlib.sha1(f"{company_id}|{ident.lower()}".encode()).hexdigest()
    existing = db.one("SELECT id, verification FROM contacts WHERE contact_key = ?", (key,))
    if existing:
        upd = {"last_checked_at": now}
        if VERIFICATION_RANK[verification] > VERIFICATION_RANK.get(existing["verification"], 0):
            upd.update(verification=verification, source_url=source_url, source=source)
        for k, v in (("name", name), ("designation", designation), ("phone", phone), ("linkedin_url", linkedin_url)):
            if v:
                db.execute(f"UPDATE contacts SET {k} = COALESCE({k}, ?) WHERE id = ?", (v, existing["id"]))
        if job_id:
            db.execute("UPDATE contacts SET job_id = COALESCE(job_id, ?) WHERE id = ?", (job_id, existing["id"]))
        db.update("contacts", existing["id"], upd)
        return existing["id"]
    return db.insert("contacts", {
        "company_id": company_id, "job_id": job_id, "name": name, "designation": designation, "email": email,
        "phone": phone, "linkedin_url": linkedin_url, "source_url": source_url, "source": source,
        "verification": verification, "contact_key": key, "last_checked_at": now, "created_at": now,
    })


def contacts_from_text(text: str, source_url: str, company_domain: str | None) -> list[dict]:
    """Recruitment emails literally present in a listing / post body."""
    out = []
    for e in extract_emails(text):
        if GENERIC_BAD.match(e):
            continue
        local = e.split("@")[0]
        designation = "Recruitment inbox" if HR_LOCALPART.match(local) else None
        # Name hint: "contact Priya Sharma at priya@x.com"
        name = None
        m = re.search(r"(?:contact|reach out to|email|write to|send (?:your )?(?:cv|resume) to)\s+([A-Z][a-z]+(?:\s[A-Z][a-z]+){0,2})\s*(?:at|on|via|:|\()?\s*" + re.escape(e), text, re.I)
        if m:
            name = m.group(1)
        out.append({"email": e, "name": name, "designation": designation, "source_url": source_url,
                    "verification": "publicly_listed"})
    return out


def is_personal_email(email: str) -> bool:
    return email.split("@")[-1].lower() in PERSONAL_DOMAINS
