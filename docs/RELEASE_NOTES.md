## JobHunt Agent v0.2.0 — now on Android

The local-first job-hunting agent now runs on **Android phones and tablets** as well as macOS and Windows. Free, no account, no paid AI subscription or mandatory API key — and on every platform your data stays on your device.

### Downloads
| Platform | File |
|---|---|
| Android 7.0+ (64-bit phones/tablets) | `JobHuntAgent-Android.apk` |
| Windows 10/11 (64-bit) | `JobHuntAgent-Windows-x64-Setup.exe` |
| macOS 11+ (Apple Silicon M1–M4) | `JobHuntAgent-macOS-arm64.zip` (and `.dmg` when available) |

`SHA256SUMS.txt` lists checksums for all files. The Android APK is signed with the JobHunt Agent release key
(certificate SHA-256 `41:D9:5B:98:D7:A2:86:BB:06:2D:78:E4:D0:04:62:38:FE:B1:EF:48:CB:05:40:44:47:0D:0C:FB:7D:B7:58:B3`).

### New in 0.2.0
- **Android app**: the same on-device engine and interface as the desktop app — resume parsing, multi-source discovery, duplicate detection, explainable matching, status monitoring, company research and application tracking. Runs entirely on the phone (a private service on 127.0.0.1); nothing is sent to any server of ours.
- **Phone-friendly interface**: slide-out navigation, single-column layouts, full-screen job details — also used by narrow desktop windows.
- Location filter that understands city spellings (Bengaluru = Bangalore, Gurugram = Gurgaon…) and an experience filter ("match my experience" or a fixed range).

### Everything from 0.1.0
Job discovery from public APIs and feeds (Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee, Personio, Workable, career pages, Remotive, Remote OK, Arbeitnow, Jobicy, Himalayas, We Work Remotely, Hacker News); optional free-key sources (Adzuna, Jooble, Reddit, SearXNG/Brave web search for LinkedIn); LinkedIn & restricted portals via alert e-mail and URL/text import; one card per real vacancy; 0–100 explainable match score without AI (optional local AI); status monitoring with evidence; public recruiter contacts with verification labels; application tracker; backup/restore and export.

### Install notes
- **Android:** download the APK, open it and allow "Install unknown apps" for your browser/file manager when asked (the app isn't on Google Play yet). Scans run while the app is open. Optional local AI (Ollama) is a desktop feature; on Android everything uses the built-in algorithms.
- **macOS:** not notarised by Apple yet — on first launch right-click the app → **Open** → **Open**.
- **Windows:** SmartScreen may warn about an unrecognised app → **More info** → **Run anyway**. Requires the WebView2 Runtime (preinstalled on Windows 11/current Windows 10).

### Testing done for this release
- Automated backend tests on Linux CI with the desktop dependency set **and** with the Android dependency set (pydantic v1, pure-Python string matching).
- Android: built and signed in CI, signature verified against the release certificate, then installed and launched on an Android 14 (API 34) x86_64 emulator — on-device Python service started, bundled UI served, token enforced, and the interface rendered (see the CI run's smoke-test screenshot). Not yet verified on a physical Android phone.
- Windows: built in CI, silently installed, launched from the install location and smoke-tested, then uninstalled.
- macOS: built and smoke-tested in CI when Apple Silicon runners are available; otherwise built from the same commit on a physical Apple Silicon Mac and smoke-tested.
