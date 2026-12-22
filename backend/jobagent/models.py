"""Shared data structures passed between connectors, normaliser and ingestion."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class RawJob:
    """What a connector produces. Only fields the source actually provided are filled.

    Connectors must never fabricate values; unknown fields stay ``None``.
    """

    source: str                    # connector id, e.g. "greenhouse"
    source_job_id: str             # stable id inside that source (fallback: url)
    title: str
    url: str | None = None          # listing URL (original page / post URL)
    apply_url: str | None = None
    company: str | None = None
    company_website: str | None = None
    company_logo: str | None = None
    location: str | None = None
    description_html: str | None = None
    description: str | None = None
    posted_at: str | None = None
    valid_through: str | None = None
    employment_type: str | None = None
    work_mode: str | None = None    # if the source states it explicitly
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    salary_text: str | None = None
    experience_text: str | None = None
    seniority: str | None = None
    department: str | None = None
    requisition_id: str | None = None
    tags: list[str] = field(default_factory=list)
    kind: str = "job"               # job | post
    author_name: str | None = None
    author_url: str | None = None
    board: str | None = None        # e.g. ATS token so closures can be detected
    completeness: str = "full"      # full | partial (description missing/snippet only)
    live_listing: bool = True       # True = currently listed in a live feed/API; False = search index, alert e-mail, import
    contacts: list[dict] = field(default_factory=list)  # [{name, email, linkedin_url, designation}] only if explicitly present
    raw: dict[str, Any] | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class NormalizedJob:
    raw: RawJob
    title: str
    title_key: str
    company_name: str | None
    company_key: str | None
    location_text: str | None
    location: dict
    work_mode: str | None
    employment_type: str | None
    experience_min: float | None
    experience_max: float | None
    seniority: str | None
    salary: dict | None
    description: str
    description_html: str | None
    skills: dict                     # {"required": [...], "preferred": [...]}
    requisition_id: str | None
    url: str | None
    url_key: str | None
    apply_url: str | None
    apply_url_key: str | None
    content_hash: str | None
    simhash: str | None
    posted_at: str | None
    valid_through: str | None
    visa_sponsorship: str | None


@dataclass
class IngestResult:
    job_id: int
    outcome: str          # new | duplicate | updated | reopened_new
    match_type: str       # original | source_id | url | fuzzy
    confidence: float
    reason: str = ""


@dataclass
class FetchResult:
    jobs: list[RawJob] = field(default_factory=list)
    # board -> every source_job_id currently listed on that fully fetched board
    # (relevant or not). Used for closure detection: listed IDs missing here are closed.
    board_listings: dict[str, set[str]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    discovered_boards: list[dict] = field(default_factory=list)  # [{ats, token, name}] found via search
    status: str = "ok"     # ok | partial | failed | restricted | needs_config
    error: str | None = None
