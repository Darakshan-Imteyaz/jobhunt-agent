# Job sources — research & status

Endpoints marked **verified** were called live on **2026-12-22** from the development machine.
"Implemented" means a connector exists and has automated tests with recorded/mocked responses.

## Implemented, no key needed

| Source | Access | Verified | Notes / terms |
|---|---|---|---|
| Greenhouse | `boards-api.greenhouse.io/v1/boards/{token}/jobs` (+ `/jobs/{id}` for descriptions) | ✅ 200 | Includes `requisition_id`, `company_name`, `application_deadline`. Full board listing → reliable closure detection. |
| Lever | `api.lever.co/v0/postings/{company}?mode=json` (EU fallback `api.eu.lever.co`) | ✅ 200 | `workplaceType`, `salaryRange`, commitment. |
| Ashby | `api.ashbyhq.com/posting-api/job-board/{org}?includeCompensation=true` | ✅ 200 | `isRemote`, `workplaceType`, compensation summary. |
| SmartRecruiters | `api.smartrecruiters.com/v1/companies/{id}/postings?q=` (+ detail) | ✅ 200 | Large boards → keyword search per role; therefore no closure inference. |
| Recruitee | `{company}.recruitee.com/api/offers/` | ✅ 200 | Exposes an application mailbox → stored as "publicly listed" contact. |
| Personio | `{company}.jobs.personio.de/xml` | ✅ 200 | XML feed. |
| Workable | `POST apply.workable.com/api/v3/accounts/{account}/jobs` (+ v2 detail) | ✅ 200 | Pagination token; board only treated as complete when pagination finishes. |
| Company career pages | Page + linked pages, schema.org `JobPosting` JSON-LD | n/a | robots.txt enforced; ATS links found on the page are routed to the ATS API. |
| Remotive | `remotive.com/api/remote-jobs?search=` | ✅ 200 | Must link back; no redistribution to other job sites (personal local use only). |
| Remote OK | `remoteok.com/api` | ✅ 200 | Must link back & credit Remote OK. Throttled to 1 request / 3 s. |
| Arbeitnow | `arbeitnow.com/api/job-board-api` | ✅ 200 | Free, non-commercial; Germany/Europe + remote. |
| Jobicy | `jobicy.com/api/v2/remote-jobs?tag=` | ✅ 200 | Credit Jobicy, apply buttons must point to original URL (they do). A newer unified endpoint exists; v2 still served. |
| Himalayas | `himalayas.app/jobs/api/search?q=&page=` | ✅ 200 | Includes `expiryDate` → used as `valid_through`. |
| We Work Remotely | `weworkremotely.com/remote-jobs.rss` | ✅ 200 | RSS. |
| HN "Who is hiring?" | `hn.algolia.com/api/v1` | ✅ 200 | Top-level comments of the latest monthly thread; original comment URL kept. |

Built-in company list (`backend/jobagent/data/seed_boards.json`): 18 Greenhouse, 5 Lever, 8 Ashby boards (incl. Indian companies Groww, CRED, Zeta, Meesho, Paytm), all verified reachable. Users add more by watching companies or via automatic discovery.

## Implemented, optional free key (disabled until configured)

| Source | Why a key | Status |
|---|---|---|
| Adzuna | Free developer key (app_id/app_key); 19 countries incl. India | Implemented per public docs; **not exercised live** (no key during development). Predicted salaries are ignored. |
| Jooble | Free key on request | Implemented per public docs; **not exercised live**. |
| Reddit hiring posts | Unauthenticated access returns **HTTP 403** (verified). Needs your own Reddit "script" app (OAuth client credentials) | Implemented; **not exercised live**. |
| Web search (SearXNG or Brave Search API) | You choose a provider; no search engine is scraped | Implemented; parsers unit-tested. LinkedIn jobs/posts + ATS-board discovery. |

## LinkedIn

`https://www.linkedin.com/robots.txt` (verified) contains `User-agent: * / Disallow: /` and states automated access is prohibited without permission; LinkedIn's User Agreement forbids scraping and there is no public Jobs API for individual developers. Therefore the app **never requests linkedin.com**, never asks for passwords/cookies, and supports LinkedIn through:

1. **Search-engine index** (Web search source): `site:linkedin.com/jobs/view` and `site:linkedin.com/posts` queries return titles/snippets/URLs. Parsed into job records (title, company, location) or hiring-post records (author, derived public profile URL `linkedin.com/in/<vanity>` from the post URL, role, company). Marked *partial* and *not verified*.
2. **Job-alert e-mail import** (`.eml` / `.mbox`): LinkedIn alert links are normalised to `linkedin.com/jobs/view/<id>` so the same job from search, alerts and imports deduplicates.
3. **Paste URL / text**: for hiring posts and jobs; the original URL is preserved and the text is parsed locally.

Status monitoring cannot verify LinkedIn listings automatically; such jobs show "Not verified" with that reason, and the user can set the status manually.

## Restricted portals (listed in the app, not scraped)

Naukri, Indeed (public API & RSS discontinued), Glassdoor, Wellfound, Foundit, Cutshort, Instahyre, Hirist — no public API, terms prohibit automated extraction and/or bot protection. Alternatives: alert e-mail import (all of these are parsed), URL/text import, and the employer's own ATS board (many startups on Wellfound/Cutshort use Greenhouse/Lever/Ashby). The Muse API returned **HTTP 403** on 2026-12-22 and is listed as unavailable.

## Adding a source

1. Create a `Connector` subclass in `backend/jobagent/connectors/` with a `SourceInfo` (id, category, access method, restrictions, credentials, config fields).
2. Implement `async fetch(ctx) -> FetchResult` returning `RawJob`s with only the fields the source really provides. Use `ctx.http` (rate-limited, retrying) and `ctx.relevant(title)` to skip irrelevant items. Fill `board_listings` only when a complete official listing was fetched.
3. Register it in `connectors/registry.py` and add a respx-mocked test in `backend/tests/test_connectors.py`.
