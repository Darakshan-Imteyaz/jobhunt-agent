-- JobHunt Agent schema (version tracked in PRAGMA user_version by db.py)
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resumes (
    id          INTEGER PRIMARY KEY,
    label       TEXT NOT NULL,
    filename    TEXT NOT NULL,
    file_hash   TEXT NOT NULL UNIQUE,
    stored_path TEXT NOT NULL,
    mime        TEXT NOT NULL,
    text        TEXT NOT NULL,
    parsed_json TEXT NOT NULL,
    parse_method TEXT NOT NULL DEFAULT 'algorithmic',
    is_active   INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);

-- The user-editable professional profile (one per resume version; active one used for search)
CREATE TABLE IF NOT EXISTS profiles (
    id          INTEGER PRIMARY KEY,
    resume_id   INTEGER REFERENCES resumes(id) ON DELETE SET NULL,
    data_json   TEXT NOT NULL,
    version     INTEGER NOT NULL DEFAULT 1,
    is_active   INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS search_profiles (
    id               INTEGER PRIMARY KEY,
    name             TEXT NOT NULL UNIQUE,
    prefs_json       TEXT NOT NULL,
    schedule_minutes INTEGER NOT NULL DEFAULT 0,   -- 0 = manual only
    enabled          INTEGER NOT NULL DEFAULT 1,
    is_default       INTEGER NOT NULL DEFAULT 0,
    last_run_at      TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS companies (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    company_key   TEXT NOT NULL UNIQUE,
    website       TEXT,
    domain        TEXT,
    about         TEXT,
    industry      TEXT,
    size          TEXT,
    headquarters  TEXT,
    locations_json TEXT NOT NULL DEFAULT '[]',
    careers_url   TEXT,
    linkedin_url  TEXT,
    logo_url      TEXT,
    ats_type      TEXT,
    ats_token     TEXT,
    watched       INTEGER NOT NULL DEFAULT 0,
    facts_json    TEXT NOT NULL DEFAULT '[]',   -- [{field, value, source_url, source, checked_at}]
    research_status TEXT NOT NULL DEFAULT 'pending', -- pending|done|failed|partial
    last_checked_at TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_companies_domain ON companies(domain);

CREATE TABLE IF NOT EXISTS jobs (
    id               INTEGER PRIMARY KEY,
    kind             TEXT NOT NULL DEFAULT 'job',   -- job | post
    title            TEXT NOT NULL,
    title_key        TEXT NOT NULL,
    company_id       INTEGER REFERENCES companies(id) ON DELETE SET NULL,
    company_name     TEXT,
    company_key      TEXT,
    location_text    TEXT,
    location_key     TEXT,
    country          TEXT,
    city             TEXT,
    work_mode        TEXT,          -- remote | hybrid | onsite | NULL (unknown)
    employment_type  TEXT,          -- full_time | part_time | contract | freelance | internship | temporary
    experience_min   REAL,
    experience_max   REAL,
    seniority        TEXT,
    salary_min       REAL,
    salary_max       REAL,
    salary_currency  TEXT,
    salary_period    TEXT,
    salary_text      TEXT,
    description_html TEXT,
    description      TEXT,
    skills_json      TEXT NOT NULL DEFAULT '[]',
    requisition_id   TEXT,
    department       TEXT,
    visa_sponsorship TEXT,          -- yes | no | NULL
    apply_url        TEXT,
    primary_source   TEXT NOT NULL,
    author_name      TEXT,          -- for hiring posts
    author_url       TEXT,
    posted_at        TEXT,
    valid_through    TEXT,
    first_seen_at    TEXT NOT NULL,
    last_seen_at     TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    content_hash     TEXT,
    simhash          TEXT,          -- 64-bit hex
    status           TEXT NOT NULL DEFAULT 'active',
    status_reason    TEXT,
    status_confidence REAL,
    status_source    TEXT,
    status_checked_at TEXT,
    status_changed_at TEXT,
    last_verified_active_at TEXT,
    pending_404      INTEGER NOT NULL DEFAULT 0,
    seen_by_user_at  TEXT,
    first_scan_id    INTEGER,
    previous_job_id  INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    match_score      REAL,
    match_json       TEXT,
    match_method     TEXT,
    match_profile_version TEXT,
    ai_analysis_json TEXT,
    quality_flags_json TEXT NOT NULL DEFAULT '[]',
    data_completeness TEXT NOT NULL DEFAULT 'full', -- full | partial (snippet/alert)
    hidden           INTEGER NOT NULL DEFAULT 0,
    profile_match    INTEGER,       -- 1 = matches the user's job titles, region, experience and exclusions
    profile_mismatch TEXT           -- why not (shown in the UI)
);
CREATE INDEX IF NOT EXISTS ix_jobs_company_key ON jobs(company_key);
CREATE INDEX IF NOT EXISTS ix_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS ix_jobs_first_seen ON jobs(first_seen_at);
CREATE INDEX IF NOT EXISTS ix_jobs_score ON jobs(match_score);
CREATE INDEX IF NOT EXISTS ix_jobs_simhash ON jobs(simhash);
CREATE INDEX IF NOT EXISTS ix_jobs_content_hash ON jobs(content_hash);
CREATE INDEX IF NOT EXISTS ix_jobs_title_key ON jobs(title_key);

-- Every place a canonical job was seen. These constraints make ingestion idempotent.
CREATE TABLE IF NOT EXISTS job_sources (
    id            INTEGER PRIMARY KEY,
    job_id        INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    source        TEXT NOT NULL,
    source_job_id TEXT NOT NULL,
    url           TEXT,
    url_key       TEXT,
    apply_url     TEXT,
    apply_url_key TEXT,
    board         TEXT,          -- e.g. greenhouse token, so closures can be detected per board
    match_type    TEXT NOT NULL,  -- original | source_id | url | fuzzy
    match_confidence REAL NOT NULL DEFAULT 1.0,
    raw_json      TEXT,
    first_seen_at TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL,
    UNIQUE (source, source_job_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_job_sources_url ON job_sources(url_key) WHERE url_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_job_sources_job ON job_sources(job_id);
CREATE INDEX IF NOT EXISTS ix_job_sources_apply ON job_sources(apply_url_key);
CREATE INDEX IF NOT EXISTS ix_job_sources_board ON job_sources(source, board);

CREATE TABLE IF NOT EXISTS job_status_history (
    id          INTEGER PRIMARY KEY,
    job_id      INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    status      TEXT NOT NULL,
    previous_status TEXT,
    reason      TEXT,
    confidence  REAL,
    evidence_url TEXT,
    check_result TEXT,   -- ok | not_found | closed_text | blocked | timeout | error | redirect | feed | board_removed | robots
    checked_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_status_hist_job ON job_status_history(job_id);

CREATE TABLE IF NOT EXISTS applications (
    id            INTEGER PRIMARY KEY,
    job_id        INTEGER NOT NULL UNIQUE REFERENCES jobs(id) ON DELETE CASCADE,
    status        TEXT NOT NULL DEFAULT 'interested',
    notes         TEXT NOT NULL DEFAULT '',
    applied_at    TEXT,
    interview_at  TEXT,
    follow_up_at  TEXT,
    follow_up_notified_at TEXT,
    recruiter_name  TEXT,
    recruiter_email TEXT,
    recruiter_url   TEXT,
    application_url TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS application_events (
    id             INTEGER PRIMARY KEY,
    application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    from_status    TEXT,
    to_status      TEXT,
    note           TEXT,
    at             TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contacts (
    id            INTEGER PRIMARY KEY,
    company_id    INTEGER REFERENCES companies(id) ON DELETE CASCADE,
    job_id        INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    name          TEXT,
    designation   TEXT,
    email         TEXT,
    phone         TEXT,
    linkedin_url  TEXT,
    source_url    TEXT NOT NULL,
    source        TEXT NOT NULL,
    verification  TEXT NOT NULL,  -- verified | publicly_listed | unverified
    contact_key   TEXT NOT NULL UNIQUE,
    last_checked_at TEXT NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_contacts_company ON contacts(company_id);

CREATE TABLE IF NOT EXISTS sources (
    id              TEXT PRIMARY KEY,
    enabled         INTEGER NOT NULL DEFAULT 1,
    config_json     TEXT NOT NULL DEFAULT '{}',
    status          TEXT NOT NULL DEFAULT 'untested', -- untested|working|degraded|failing|restricted|needs_config|disabled|unsupported
    last_attempt_at TEXT,
    last_success_at TEXT,
    fetched_total   INTEGER NOT NULL DEFAULT 0,
    new_total       INTEGER NOT NULL DEFAULT 0,
    duplicate_total INTEGER NOT NULL DEFAULT 0,
    failure_count   INTEGER NOT NULL DEFAULT 0,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    last_error      TEXT,
    rate_limited_until TEXT
);

CREATE TABLE IF NOT EXISTS scan_runs (
    id                INTEGER PRIMARY KEY,
    search_profile_id INTEGER REFERENCES search_profiles(id) ON DELETE SET NULL,
    trigger           TEXT NOT NULL,   -- manual | schedule | source_test
    status            TEXT NOT NULL,   -- running | completed | partial | failed | interrupted | cancelled
    started_at        TEXT NOT NULL,
    finished_at       TEXT,
    heartbeat_at      TEXT,
    fetched           INTEGER NOT NULL DEFAULT 0,
    new_jobs          INTEGER NOT NULL DEFAULT 0,
    duplicates        INTEGER NOT NULL DEFAULT 0,
    filtered_out      INTEGER NOT NULL DEFAULT 0,
    errors            INTEGER NOT NULL DEFAULT 0,
    log_json          TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS scan_source_runs (
    id          INTEGER PRIMARY KEY,
    scan_id     INTEGER NOT NULL REFERENCES scan_runs(id) ON DELETE CASCADE,
    source      TEXT NOT NULL,
    status      TEXT NOT NULL,   -- ok | failed | skipped | restricted | needs_config
    fetched     INTEGER NOT NULL DEFAULT 0,
    new_jobs    INTEGER NOT NULL DEFAULT 0,
    duplicates  INTEGER NOT NULL DEFAULT 0,
    filtered_out INTEGER NOT NULL DEFAULT 0,
    error       TEXT,
    started_at  TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS notifications (
    id         INTEGER PRIMARY KEY,
    type       TEXT NOT NULL,
    title      TEXT NOT NULL,
    body       TEXT NOT NULL DEFAULT '',
    job_id     INTEGER REFERENCES jobs(id) ON DELETE CASCADE,
    dedupe_key TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    read_at    TEXT
);

-- Optional embedding cache (only used when an embedding model is configured)
CREATE TABLE IF NOT EXISTS embeddings (
    owner      TEXT NOT NULL,     -- 'job:<id>' or 'profile:<version>'
    model      TEXT NOT NULL,
    text_hash  TEXT NOT NULL,
    vector     BLOB NOT NULL,
    PRIMARY KEY (owner, model)
);

-- Single-row lock so two scans can never run concurrently (also across a crashed restart)
CREATE TABLE IF NOT EXISTS locks (
    name        TEXT PRIMARY KEY,
    owner       TEXT NOT NULL,
    acquired_at TEXT NOT NULL,
    heartbeat_at TEXT NOT NULL
);
