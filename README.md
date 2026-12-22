# JobHunt Agent

A local-first, cross-platform desktop job-hunting agent. It discovers jobs from many legitimate sources worldwide, merges duplicates
into one canonical record, explains how well each job matches your resume, monitors whether listings are still open, researches
companies, collects publicly listed recruiter contacts, and tracks your applications — all on your own computer, with **no paid
service or AI subscription required**.

**Website:** https://jobhunt-agent.vercel.app/

## Download

| Platform | Installer |
|---|---|
| macOS 11+ (Apple Silicon) | [JobHuntAgent-macOS-arm64.zip](https://github.com/Darakshan-Imteyaz/jobhunt-agent/releases/latest/download/JobHuntAgent-macOS-arm64.zip) — unzip, drag to Applications |
| Windows 10/11 (64-bit) | [JobHuntAgent-Windows-x64-Setup.exe](https://github.com/Darakshan-Imteyaz/jobhunt-agent/releases/latest/download/JobHuntAgent-Windows-x64-Setup.exe) |

All versions: [Releases](https://github.com/Darakshan-Imteyaz/jobhunt-agent/releases). Install notes (macOS Gatekeeper, Windows SmartScreen) are in [docs/SETUP.md](docs/SETUP.md).

## Highlights

* **Desktop app:** Python backend + React UI in a native window (pywebview: WKWebView on macOS, WebView2 on Windows).
* **Storage:** SQLite in your user data folder; API keys in the OS keychain.
* **AI:** optional local models (Ollama / any OpenAI-compatible server). Everything also works algorithmically without AI, and results are labelled *algorithmic* or *AI-assisted*.

## Documentation

* [Architecture & decisions](docs/ARCHITECTURE.md)
* [Job sources: what's supported, verified, restricted](docs/SOURCES.md)
* [Install, update, offline/online, troubleshooting, development](docs/SETUP.md)
* [Database](docs/DATABASE.md) · [Testing](docs/TESTING.md)
* [Project status](PROJECT_STATUS.md)

## Build from source

```bash
cd backend && python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"
cd .. && npm install && npm run build
cd backend && python -m jobagent
```

Installers are built and smoke-tested by GitHub Actions (`.github/workflows/build.yml`); pushing a `v*` tag publishes a release.

License: [MIT](LICENSE).
