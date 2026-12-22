# PROJECT STATUS — JobHunt Agent

_Last updated: 2026-12-22 (session 1)_

## Architecture (decided)
Single-process desktop app: Python 3.12 backend (FastAPI on 127.0.0.1 with random port + per-launch token) and React/Vite UI shown
in a native pywebview window. SQLite (WAL), deterministic NLP baseline, optional Ollama/OpenAI-compatible AI. PyInstaller packaging
(macOS .app/.dmg, Windows Inno Setup installer), GitHub Actions matrix build. See `docs/ARCHITECTURE.md`.

## Implemented in session 1 (code written)
- [x] DB schema + migrations, settings, locks (`backend/jobagent/schema.sql`, `db.py`)
- [x] Normalisation (URL tracking removal, LinkedIn/Indeed URL canonicalisation, company/title/location keys)
- [x] Dedup engine: source-id → URL → fuzzy (req-ID, title, location, employment type, seniority, experience, description containment, SimHash); hard-conflict rules; reopened-vacancy logic; manual merge/split; transactional (`BEGIN IMMEDIATE`) & idempotent
- [x] Resume extraction (PDF via pypdf, DOCX via python-docx, magic-byte validation) + algorithmic parser (sections, dates → total experience, titles, skills, education, certs, projects, industries, role suggestions)
- [x] Multi-profession skill/role taxonomy
- [x] Explainable scorer (8 weighted components, neutral unknowns, caps), filters, relevance gate
- [x] AI provider layer (none/Ollama/OpenAI-compatible), consent for external endpoints, hallucination guard on resume enrichment, AI job analysis, embedding similarity cache, hardware detection & model recommendations
- [x] Connectors: Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee, Personio, Workable, company career pages (JSON-LD), Remotive, Remote OK, Arbeitnow, Jobicy, Himalayas, We Work Remotely, HN Who-is-hiring, Adzuna*, Jooble*, Reddit*, Web search (SearXNG/Brave)* for LinkedIn jobs/posts + ATS discovery; imports: URL, text, alert e-mails (.eml/.mbox). (*optional user key/config)
- [x] Restricted portals listed with reasons (LinkedIn direct, Naukri, Indeed, Glassdoor, Wellfound, Foundit, Cutshort, Instahyre, Hirist, The Muse)
- [x] Polite HTTP client (concurrency limit, per-host intervals, retries/backoff, Retry-After, robots.txt, pause)
- [x] Scanner (per-source error isolation & timeouts, filters, ingestion, scoring, quality flags, contacts, closure detection from official boards, discovered boards, company research) + scheduler (schedules, monitor batches, follow-up reminders, pause, crash recovery)
- [x] Status monitor with evidence rules (ATS APIs, 404 double-check, closed text, validThrough, redirects; never closes on timeout/403/429/CAPTCHA/auth/robots)
- [x] Company research (official site + Wikidata, facts with sources), contact discovery & verification labels
- [x] Scam/quality signals with evidence
- [x] Notifications (deduped, per-type in-app/desktop prefs, macOS/Windows/Linux native)
- [x] Backup/restore (validated zip, safety backup), JSON/CSV export, merge-import
- [x] Local API (token + host check + CSP) and full UI: Dashboard/onboarding, Discover, Recommended, Saved, Applications (board/list), Companies, Contacts, Profile, Preferences, Scan activity, Notifications, Sources, Settings; light/dark
- [x] Packaging scripts (PyInstaller spec, macOS dmg script, Windows PowerShell + Inno Setup), icon generator, CI workflow
- [x] Tests: normalisation, 20 dedup cases, 13 status-monitor cases, resume PDF/DOCX + matching, connectors (mocked), end-to-end API flow

## Release & website (2026-12-22)
- **Release v0.1.0:** https://github.com/Darakshan-Imteyaz/jobhunt-agent/releases/tag/v0.1.0
  - Windows: `JobHuntAgent-Windows-x64-Setup.exe` — built by GitHub Actions (windows-latest); silent install → launch → smoke test → uninstall passed in CI.
  - macOS: `JobHuntAgent-macOS-arm64.zip` — GitHub's macOS arm64 runners were unavailable ("not acquired… capacity constraints"), so built locally on Apple Silicon from the same commit, ad-hoc signed, unzipped and smoke-tested (7/7 checks). `hdiutil` (.dmg) is blocked in the agent environment; the workflow now adds a .dmg to an existing release when re-run (`gh release upload --clobber`).
  - `SHA256SUMS.txt` verified against downloads from the `latest/download` URLs.
- **Website:** https://jobhunt-agent.vercel.app (repo https://github.com/Darakshan-Imteyaz/jobhunt-agent-website, Vercel project `jobhunt-agent`, Git-connected → every push to main deploys).
- Not yet done: notarised macOS build (needs Apple Developer account), Intel-Mac build, test on a physical Windows PC.

## Test results (2026-12-22, macOS arm64, 8 GB, Python 3.12.16 via uv)
Setup: `cd backend && ~/Library/Python/3.9/bin/uv venv -p 3.12 .venv && uv pip install -p .venv/bin/python -e ".[dev]"`

**Session 2 (location/experience filters):** alias-aware city/country matching, Location + Experience filters on job lists,
"match my profile experience" preference, auto-disable Worldwide when places are added → **73 passed**, app rebuilt & relaunched.

**Automated:** first run had 9 failures → fixed (role-family generic-word weighting, "founded N years ago" experience,
"City, ST" locations, HN location case, test fixtures disabling network research, graceful shutdown). **Re-run: 68 passed, 0 failed.**

**macOS package:** PyInstaller build of `dist/JobHunt Agent.app` ✅ (65 MB). Launched the bundled app: native window, backend up,
UI served (200), OS keychain in use, ~94 MB memory ✅. The `.dmg` step (`codesign` ad-hoc + `hdiutil`) was blocked from automated
execution and must be run manually (last lines of `packaging/build_macos.sh`). Install from DMG / uninstall not yet tested.
**Windows:** not built (needs a Windows machine or the GitHub Actions workflow).

**UI:** `npm run build` ✅ (365 kB JS / 108 kB gzip); oxlint 0 errors, 14 style warnings (setState in effects).

**Live smoke test (headless server, real network):**
- Auth: no token → 401 ✅; UI served ✅
- Resume DOCX upload → profile (name, headline, ~3.4 yrs, roles Frontend/React/Full Stack) ✅; 2 false-positive skills found → aliases tightened
- Full scan, 13 sources, 0 errors, 4.5 min: 857 fetched, 282 new, 26 cross-source duplicates, 549 filtered; Workable/career pages correctly "needs configuration"
- Re-scan of 7 sources: 279 fetched, **0 new**, 233 duplicates ✅; min-interval politeness skip ✅
- Status checks on 16 live jobs: Greenhouse/Lever via API (0.95), pages (0.65–0.85), Himalayas 403 → unchanged ✅
- Company research (Stripe): Wikidata + official site, facts with sources ✅
- Memory: ~98 MB after the full scan ✅

## Not yet verified / known gaps
- Live end-to-end scans against real sources from the app (endpoints themselves were verified with curl).
- Adzuna / Jooble / Reddit / Brave connectors untested live (need user keys).
- macOS package build & launch not yet run; Windows build requires a Windows machine or the CI workflow; neither tested.
- Company-size / industry preferences are stored but only lightly used (sources rarely provide them).
- Seniority preference is stored but not used as a hard filter.
- No in-app auto-updater (documented manual update via new installer).
- macOS build is not notarised (requires Apple Developer account).

## Next steps
1. Apply files, run tests, fix failures.
2. `npm install lucide-react@latest` if the pinned version conflicts; `npm run build`.
3. Run the app from source (`python -m jobagent`), do a real scan with a sample resume, verify UI flows.
4. Build macOS dmg (`packaging/build_macos.sh`) and test install/launch/uninstall on the 8 GB Mac; measure RAM.
5. Push to GitHub, run CI for Windows installer; test on a Windows device.
