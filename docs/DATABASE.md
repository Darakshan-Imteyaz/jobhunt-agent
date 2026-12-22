# Database

SQLite (WAL) at `<data dir>/jobagent.sqlite3`; schema in `backend/jobagent/schema.sql`, version in `PRAGMA user_version`.

| Table | Purpose |
|---|---|
| `jobs` | One row per **canonical vacancy** (or hiring post). Normalised fields, status (+reason, confidence, timestamps), match score/explanation, quality flags, `previous_job_id` for re-opened vacancies, `seen_by_user_at` (= "new"). |
| `job_sources` | Every place a job was seen. `UNIQUE(source, source_job_id)` and partial `UNIQUE(url_key)` make ingestion idempotent. `board` enables closure detection. `match_type`/`match_confidence` explain merges. |
| `job_status_history` | Every status check with evidence URL and result code. |
| `companies` | Company profile + `facts_json` (field, value, source, source_url, checked_at), ATS type/token, `watched` (1 user, 2 auto-discovered). |
| `contacts` | Only publicly found contacts; `verification` ∈ verified / publicly_listed / unverified; unique `contact_key`. |
| `applications`, `application_events` | User-managed tracker; never written by scans. |
| `resumes`, `profiles` | Resume versions (file stored in `resumes/`), editable profiles; one active. |
| `search_profiles` | Saved searches: preferences JSON, schedule, default flag. |
| `sources` | Per-source enabled/config/health/counters. Secrets are NOT here (OS keychain). |
| `scan_runs`, `scan_source_runs` | Scan history and per-source results/logs. |
| `notifications` | `UNIQUE(dedupe_key)` prevents repeated notifications. |
| `locks` | Persisted scan lock with heartbeat (crash-safe). |
| `embeddings` | Optional cache when an embedding model is configured. |
| `settings` | Key/value JSON settings. |
