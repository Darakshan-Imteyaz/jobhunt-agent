## JobHunt Agent v0.1.0 — first public release

A local-first desktop job-hunting agent for macOS and Windows. Free, no account, no paid AI subscription or mandatory API key.

### Downloads
| Platform | File |
|---|---|
| macOS 11+ (Apple Silicon M1–M4) | `JobHuntAgent-macOS-arm64.zip` — unzip, then drag **JobHunt Agent** to Applications |
| Windows 10/11 (64-bit) | `JobHuntAgent-Windows-x64-Setup.exe` |

`SHA256SUMS.txt` contains checksums for both files.

### What's included
- Resume upload (PDF/DOCX) → editable professional profile with suggested target roles (any profession)
- Job discovery from public APIs and feeds: Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee, Personio, Workable, company career pages, Remotive, Remote OK, Arbeitnow, Jobicy, Himalayas, We Work Remotely, Hacker News "Who is hiring?"; optional (your own free key): Adzuna, Jooble, Reddit, web search via SearXNG/Brave for LinkedIn jobs & hiring posts
- LinkedIn and other restricted portals via job-alert e-mail import and URL/text import (no scraping, no passwords)
- Cross-source duplicate detection — one card per real vacancy, with every source link kept
- Explainable 0–100 match score (matched/missing skills, experience, location…), works without AI; optional local AI via Ollama/OpenAI-compatible servers
- Job status monitoring (active / closed / expired / unverifiable) with evidence
- Company research and publicly listed recruiter contacts with verification labels
- Application tracker (board + list), notes, reminders, notifications
- Location (city aliases) and experience filters, saved searches, scheduled scans
- Backup/restore, JSON/CSV export, everything stored locally

### Install notes
- **macOS:** the app is ad-hoc signed but not notarised by Apple. On first launch, right-click the app → **Open** → **Open** (or System Settings → Privacy & Security → *Open Anyway*).
- **Windows:** per-user install, no admin rights. SmartScreen may warn about an unrecognised publisher → **More info** → **Run anyway**. Requires the Microsoft Edge WebView2 Runtime (preinstalled on Windows 11 and current Windows 10).
- Scans run while the app is open and the computer is awake.

### Testing done for this release
- 73 automated backend tests (dedup, status monitoring, resume parsing, matching, connectors, end-to-end API flows)
- Windows installer: built on a GitHub-hosted Windows runner; silently installed, launched from the install location (local API, bundled UI, database, auth checks) and silently uninstalled — all passed.
- macOS app: GitHub's Apple Silicon runners were unavailable (capacity), so the macOS build was produced from the same commit on a physical Apple Silicon Mac, ad-hoc signed, zipped, then unzipped and smoke-tested (same checks) — all passed. A .dmg will be added when CI capacity allows.
- Manually verified on a physical Apple Silicon Mac (8 GB): live scans across 13 sources, re-scan deduplication, status checks, company research, ~95 MB memory use.
- Not yet verified on a physical Windows PC or on Intel Macs (Intel Macs are not supported by this build).
