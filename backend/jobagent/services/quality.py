"""Evidence-based job quality & scam signals. Never labels a job fraudulent on weak signals;
each flag carries its evidence and a severity (info | warning | high)."""
from __future__ import annotations

import re

from ..dedup.normalize import domain_of
from ..nlp.extract import extract_emails
from .contacts import is_personal_email

PAYMENT = re.compile(r"\b(registration fee|security deposit|refundable deposit|training fee|processing fee|pay (?:a|the) fee|"
                     r"(?:send|transfer|deposit) (?:money|payment|funds)|purchase (?:a|your) (?:laptop|equipment|starter kit)|"
                     r"fee of (?:rs\.?|inr|₹|\$)|pay (?:rs\.?|inr|₹|\$)\s?\d|gift cards?|crypto(?:currency)? payment)\b", re.I)
MESSAGING_ONLY = re.compile(r"\b(telegram|whatsapp|signal|wechat)\b.{0,40}\b(contact|message|text|apply|interview|reach)\b|"
                            r"\b(contact|message|text|apply|interview|reach)\b.{0,40}\b(telegram|whatsapp|wechat)\b", re.I)
TOO_GOOD = re.compile(r"\b(earn|make)\s+(?:up to\s+)?(?:\$|₹|rs\.?|inr|€|£)\s?\d[\d,]*\s*(?:k\b)?\s*(?:per|/|a)\s*(day|week|hour)\b.{0,60}"
                      r"|\b(no experience (?:needed|required)).{0,80}\b(high (?:pay|salary|income))\b|\bget rich\b|\bunlimited earning", re.I)
URGENCY = re.compile(r"\b(act now|limited slots|only today|hurry|immediate payment)\b", re.I)
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "rb.gy", "cutt.ly", "is.gd", "shorturl.at", "tiny.cc", "ow.ly"}
DATA_REQUEST = re.compile(r"\b(bank (?:account|details)|aadhaar|pan card|ssn|social security number|passport (?:copy|number))\b.{0,60}\b(before|to (?:apply|proceed|register))\b", re.I)


def assess(job: dict) -> list[dict]:
    flags: list[dict] = []
    text = f"{job.get('title') or ''}\n{job.get('description') or ''}"

    def add(code, severity, message, evidence=None):
        flags.append({"code": code, "severity": severity, "message": message, "evidence": (evidence or "")[:200]})

    m = PAYMENT.search(text)
    if m:
        add("payment_request", "high", "Listing asks candidates to pay money — legitimate employers do not charge applicants.", m.group(0))
    m = DATA_REQUEST.search(text)
    if m:
        add("sensitive_data", "high", "Asks for sensitive personal/financial documents before applying.", m.group(0))
    m = MESSAGING_ONLY.search(text)
    if m:
        add("messaging_app", "warning", "Recruitment handled via a messaging app — common in recruitment scams; verify the employer.", m.group(0))
    m = TOO_GOOD.search(text)
    if m:
        add("unrealistic_pay", "warning", "Pay claims look unrealistic for the stated requirements.", m.group(0))
    if URGENCY.search(text):
        add("pressure", "info", "Uses pressure/urgency language.", URGENCY.search(text).group(0))
    if not job.get("company_name") and job.get("kind") != "post":
        add("no_employer", "warning", "Employer identity is not stated.")
    for e in extract_emails(text):
        if is_personal_email(e) and job.get("company_name"):
            add("personal_email", "warning", f"Uses a personal e-mail domain ({e.split('@')[1]}) for a company role — verify via the official website.", e)
            break
    apply_dom = domain_of(job.get("apply_url"))
    if apply_dom in SHORTENERS:
        add("shortened_link", "warning", "Application link uses a URL shortener that hides the destination.", job.get("apply_url"))
    if job.get("salary_min") and job.get("salary_max") and job["salary_max"] > job["salary_min"] * 5:
        add("salary_range", "info", "Unusually wide salary range.")
    desc = job.get("description") or ""
    if job.get("data_completeness") == "full" and 0 < len(desc) < 150:
        add("thin_description", "info", "Very short description; key details may be missing.")
    if job.get("status") in ("closed", "expired", "unavailable"):
        add("not_active", "info", f"Listing is {job['status']}.")
    return flags


def repeated_listing_flag(db, job: dict) -> dict | None:
    """Same title posted under many different company names with near-identical text."""
    if not job.get("simhash"):
        return None
    n = db.scalar("SELECT COUNT(DISTINCT company_key) FROM jobs WHERE simhash = ? AND id != ?", (job["simhash"], job["id"]))
    if n and n >= 3:
        return {"code": "repeated_text", "severity": "warning",
                "message": f"Identical description appears under {n + 1} different company names.", "evidence": ""}
    return None
