## JobHunt Agent v0.3.0 — searches built around *your* job titles and region

Free, local-first job-hunting agent for macOS and Windows. No account, no paid AI subscription, no mandatory API keys; your data stays on your computer.

### Downloads
| Platform | File |
|---|---|
| Windows 10/11 (64-bit) | `JobHuntAgent-Windows-x64-Setup.exe` |
| macOS 11+ (Apple Silicon M1–M4) | `JobHuntAgent-macOS-arm64.zip` (and `.dmg` when available) |

`SHA256SUMS.txt` lists checksums for the files.

### What's new
- **Job search basics in your profile** — job titles, region (countries, cities, remote preference or anywhere) and years of experience are asked up front and used by every search. A banner reminds you if anything is missing, and scans wait until it's complete.
- **Your settings no longer reset** — uploading another resume keeps the titles, region, experience and preferences you entered, and Discover's filters are remembered correctly between pages.
- **Title-first, strictly in your region** — jobs must match one of *your* job titles (Developer = Engineer, Sr./Junior ignored) and be located in your chosen countries/cities (or remote and open to your country, if you allow remote). Jobs outside your region or without a stated location are no longer shown. Searches use the titles you set, not titles guessed from skills.
- **Experience within ±1 year** — a job asking for one year more or less than your experience still matches, in filters, scans and match scores.
- **Never show internships** — one switch permanently hides intern, trainee, apprentice, co-op, working-student and similar roles.
- **Better resume parsing** — every item in your skills section is kept (not only skills from the built-in list), "Skills: …" and "Technologies used: …" lines are read anywhere in the resume, list formats with slashes/bullets/parentheses are handled, the built-in skill list grew to 360+ skills across tech, data, design, marketing, HR, finance and operations, and your city is detected from the resume header.
- **"Only jobs matching my profile"** on Discover (on by default); jobs already found are re-checked whenever you change your profile — nothing is deleted.

### Install notes
- **macOS:** unzip, drag **JobHunt Agent** to Applications. Not notarised by Apple yet — on first launch right-click the app → **Open** → **Open**.
- **Windows:** SmartScreen may warn about an unrecognised app → **More info** → **Run anyway**. Requires the WebView2 Runtime (preinstalled on Windows 11/current Windows 10).

### Testing done for this release
- Automated backend tests (dedup, status monitoring, resume parsing, strict title/region/experience matching, internship exclusion, profile basics surviving a new resume, Discover filtering, end-to-end API flows).
- Windows: built in CI, silently installed, launched from the install location and smoke-tested, then uninstalled.
- macOS: built and smoke-tested in CI when Apple Silicon runners are available; otherwise built from the same commit on a physical Apple Silicon Mac and smoke-tested.

The Android app is paused for this release.
