# Testing

Run: `cd backend && python -m pytest -q` (no network needed; HTTP is mocked with respx).

| File | Covers |
|---|---|
| `test_normalize.py` | URL tracking removal & identity params, LinkedIn/Indeed URL variants, company/title keys, locations, experience, salary, skills, sections, work mode, requisition IDs |
| `test_dedup.py` | same job same source; across 4 sources (incl. LinkedIn snippet, aggregator with official apply link, career page); tracking params; slightly different titles; minor description changes; different locations; different / same requisition IDs; same title different vacancy; seniority & employment type; repeated scans; concurrent ingestion (4 threads); restart persistence; closed job relisted / reopened later / soon after; LinkedIn post via search + import; manual merge/split; user application never overwritten |
| `test_monitor.py` | active, closed text, validThrough expired, 404 needs 2 checks, timeout, 403/CAPTCHA, auth-required, redirect to generic page, robots disallow, LinkedIn not checked, Greenhouse API 404, board-removal closure, empty-board safety |
| `test_resume_matching.py` | PDF + DOCX extraction/parsing, invalid files, explainable scoring, unknown data not inflated, location/mode caps, experience gap, filters, relevance |
| `test_connectors.py` | Greenhouse (board listing incl. irrelevant jobs), board failure isolation, Lever, Remotive, HN parsing, LinkedIn search parsing, ATS detection, JSON-LD, alert e-mail import |
| `test_app_flow.py` | token auth; resume upload → profile edit → scan with a failing source isolated → cross-source dedup → applications → second scan creates nothing new & no repeat notifications → export/wipe/import twice → backup/restore; LinkedIn import needs text; AI unavailable → algorithmic fallback; external AI needs consent; concurrent scan rejected; invalid resume |

Manual checks still required on real devices: installers, first launch, notifications permission, data persistence across app restarts, uninstall, RAM usage during scans on an 8 GB machine.
