# JobHunt Agent — Architecture

## 1. Constraints that drove the design

| Constraint | Consequence |
|---|---|
| Must run on an 8 GB RAM laptop without GPU | One lightweight process; no Electron/Chromium bundle, no Docker, no always-on LLM. |
| Python-first, mature AI/NLP ecosystem | Backend, connectors, AI, scheduler, packaging all Python. |
| Native desktop app on macOS + Windows | `pywebview` uses the OS web engine (WKWebView on macOS, WebView2 on Windows) → ~40–80 MB RAM instead of ~300 MB for Electron. |
| Local-first, no cloud, no paid services | SQLite (WAL) in the per-user app-data folder; all processing local. |
| No mandatory AI | Every AI feature has a deterministic fallback (rules, taxonomy, TF‑IDF, fuzzy matching). LLMs are optional providers. |
| Duplicates must never reappear | Transactional, idempotent ingestion with DB unique constraints + multi-signal fuzzy matcher. |
| Respect platform terms | Connectors only use public APIs/feeds; robots.txt honoured for page fetches; restricted portals are listed honestly as "restricted". |

## 2. Process model

```
┌──────────────────────── JobHunt Agent (single OS process) ─────────────────────────┐
│  pywebview window (native WebView) ──HTTP+token──►  FastAPI on 127.0.0.1:<random>  │
│        React SPA (static build)                         │                           │
│                                                         ├─ Scheduler (asyncio)      │
│                                                         ├─ Scanner pipeline         │
│                                                         ├─ Status monitor           │
│                                                         ├─ Connectors (httpx, rate- │
│                                                         │   limited, retry/backoff) │
│                                                         ├─ Dedup / ingestion        │
│                                                         ├─ Resume parser / matcher  │
│                                                         └─ AI provider layer ──────►│ optional Ollama / OpenAI-compatible
│                                                      SQLite (WAL) + resumes folder  │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

* The API binds to `127.0.0.1` only, on a random free port, and requires a random per-launch token (`X-Agent-Token`). Host-header checks block DNS-rebinding.
* A lock file enforces a single running instance per user (protects SQLite and the scheduler).
* `python -m jobagent --server` runs the same backend headless (dev mode, `npm run dev` proxies to it).

## 3. Technology choices

| Area | Choice | Why / alternatives rejected |
|---|---|---|
| Desktop shell | pywebview 5 | Native web engines, Python-native, small. Electron: too heavy for 8 GB. Tauri: needs Rust toolchain + Python sidecar (two processes). |
| UI | React 19 + Vite, hand-built design system (CSS variables, light/dark) | Already the repo's template; fast, no UI-kit lock-in. |
| API | FastAPI + uvicorn | Typed, async, tiny overhead. |
| HTTP | httpx (async) with per-host token bucket, global concurrency semaphore, exponential backoff, robots.txt cache | Controlled network usage. |
| DB | SQLite (stdlib `sqlite3`, WAL, `BEGIN IMMEDIATE` for ingestion) | Zero-install, ACID, unique constraints for idempotency. ORM avoided to keep SQL explicit for dedup logic. |
| Resume parsing | `pypdf` (BSD) + `python-docx` (MIT) | Pure Python, permissive licences (PyMuPDF is AGPL). |
| NLP fallback | Curated multi-profession skill/role taxonomy, regex date/experience parser, `rapidfuzz`, in-house TF‑IDF cosine, SimHash/shingles | Deterministic, explainable, <10 MB RAM. |
| Generative AI (optional) | Ollama or any OpenAI-compatible endpoint (LM Studio, llama.cpp server, or a user-supplied cloud key) | Provider-independent; nothing downloaded automatically. |
| Embeddings (optional) | Ollama embedding model if present (e.g. `nomic-embed-text`), else TF‑IDF | No forced 100 MB+ downloads. |
| Credentials | OS keychain via `keyring`, fallback to a 0600 file | No plaintext secrets in the DB. |
| Packaging | PyInstaller → macOS `.app` + `.dmg`; Windows one-folder build + Inno Setup installer; GitHub Actions matrix for both | Each package must be built on its own OS. |

## 4. Data flow of a scan

1. Load active profile (user-corrected) + search profile preferences.
2. Build queries (target roles × locations, deduplicated).
3. Run each enabled connector **independently** (own error boundary, timeout, rate limit) — failures are recorded per source.
4. Connector output → `RawJob` → normaliser (HTML→text, title/company/location normalisation, salary/experience/work-mode extraction, skill extraction).
5. Relevance pre-filter (target roles, locations, filters) — irrelevant feed items are not stored.
6. **Ingestion** (one `BEGIN IMMEDIATE` transaction per job):
   1. `(source, source_job_id)` unique → existing record (seen again).
   2. normalised URL unique (tracking params removed) → existing record.
   3. fuzzy candidate match within the same company key: requisition-ID, title, location, employment type, experience, description containment/SimHash → merge or not, with confidence.
   4. otherwise insert new canonical job and attach source.
   Merges attach the new source link, fill missing fields, never create a notification and never count as "new".
7. Score new/changed jobs (algorithmic always; AI narrative optional/on demand).
8. Scam/quality rules; company research (official site, Wikidata) and public contact discovery, throttled.
9. For ATS boards fully fetched: jobs no longer listed → `closed` with evidence.
10. Notifications only for jobs inserted in this scan (unique `dedupe_key`).
11. Scan + per-source stats persisted (`scan_runs`, `scan_source_runs`, `sources`).

## 5. Job status model

Statuses: `active`, `closed`, `expired`, `unavailable`, `unknown`, `requires_verification`.
Evidence-based transitions only (see `jobagent/services/monitor.py`): timeouts, 401/403/429, CAPTCHAs or robots-disallowed pages never close a job; a 404/410 must be confirmed by a second check before `unavailable`; explicit "no longer accepting applications" text, `validThrough` in the past, removal from a fully-fetched official ATS board, or feed expiry dates are the accepted evidences. Every check writes `job_status_history`.

## 6. Matching

Weighted, configurable, explainable components (skills required/preferred, title/role relevance, experience, seniority, location/work-mode, employment type, salary, semantic similarity). Unknown data is scored neutrally and reported as unknown — never assumed matching. Output stores matched/missing skills, gaps, strengths, concerns and `method` = `algorithmic` or `ai-assisted`.

## 7. Source policy

See `docs/SOURCES.md` for the per-source research (verified live on 2026-12-22), including which portals are restricted and the legitimate alternatives (job-alert email import, URL/text import, search-engine index via a user-chosen search provider).
