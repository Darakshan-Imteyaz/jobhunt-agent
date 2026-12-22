# Setup, installation & troubleshooting

## Install (end users)

* **macOS (11+, Apple Silicon):** unzip `JobHuntAgent-macOS-arm64.zip` (double-click), drag *JobHunt Agent* to Applications. (Intel Macs aren't supported by the released build; run from source.)
  The build is ad-hoc signed, not notarised: on first launch right-click the app → **Open** → **Open** (or System Settings → Privacy & Security → *Open Anyway*).
* **Windows 10/11 (64-bit):** run `JobHuntAgent-Windows-x64-Setup.exe` (per-user install, no admin). If SmartScreen warns about an unrecognised app: **More info → Run anyway**. Requires Microsoft Edge WebView2 Runtime, which is preinstalled on Windows 11 and current Windows 10; otherwise install it from Microsoft.

Everything runs inside the app — no terminals, servers or accounts. Data lives in:

| OS | Folder |
|---|---|
| macOS | `~/Library/Application Support/JobHuntAgent` |
| Windows | `%LOCALAPPDATA%\JobHuntAgent` |

API keys are stored in the macOS Keychain / Windows Credential Manager.

## Updates

Install the newer `.dmg` / setup `.exe` over the old version. User data is kept (it's outside the program folder) and the database schema is migrated automatically on start. New releases are produced by the GitHub Actions workflow on version tags (`.github/workflows/build.yml`).

## Uninstall

macOS: delete the app; optionally delete the data folder. Windows: *Settings → Apps → JobHunt Agent → Uninstall*; the data folder is kept intentionally — delete it manually for a full removal. Use **Settings → Data & privacy** to back up or delete data first.

## Optional local AI

1. Install [Ollama](https://ollama.com) (free).
2. `ollama pull llama3.2:3b` (≈2 GB, fine for 8 GB RAM) and optionally `ollama pull nomic-embed-text`.
3. In the app: **Settings → AI models → Ollama**, model `llama3.2:3b`, embedding `nomic-embed-text`, **Test connection**.

LM Studio / llama.cpp servers work via "OpenAI-compatible". Hosted APIs with your own key work too, but require explicit consent because resume text would leave your computer.

## What works offline / online

| Feature | Offline | Internet |
|---|---|---|
| Resume parsing, profile editing, matching, dedup, tracker, backup, export | ✅ | — |
| Local AI (Ollama) | ✅ | — |
| Job discovery, status monitoring, company research | — | required |
| Alert e-mail / text import | ✅ (parsing) | URL import needs internet |

## Developers

```bash
# backend (Python 3.10+; dev machine used uv-managed Python 3.12)
cd backend && python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q

# UI
npm install && npm run build      # outputs to backend/jobagent/static

# run the desktop app from source
python -m jobagent                # from backend/ with the venv active
# or headless API for UI development:
JOBAGENT_DEV_TOKEN=dev python -m jobagent --server     # http://127.0.0.1:8765
VITE_DEV_TOKEN=dev npm run dev                          # http://localhost:5173
```

Packaging: `bash packaging/build_macos.sh` on a Mac, `packaging\build_windows.ps1` on Windows (needs Inno Setup). Each package must be built on its own OS.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "JobHunt Agent is already running" | Another window owns the data folder; it is reused. If the app crashed, delete `.instance.lock`/`.instance.json` in the data folder. |
| Blank window on Windows | Install the WebView2 Runtime. |
| A source shows *Failing* | Open Sources → see *Last error*; one failing source never stops the others. Rate-limited sources pause automatically. |
| No desktop notifications on macOS | Allow notifications for "Script Editor" in System Settings → Notifications (the app uses AppleScript notifications). |
| Logs | Settings → Data & privacy → Open logs (`logs/jobagent.log`). |
| Scans don't run overnight | Scans only run while the app is open and the computer is awake. |
