"""End-to-end flows through the HTTP API with fake connectors (no network):
resume upload -> profile -> scan -> dedup across scans -> applications -> backup/restore -> export/import,
plus source-failure isolation, scan locking, auth and AI-unavailable fallback."""
import asyncio
import io

import pytest
from fastapi.testclient import TestClient

from jobagent.api.app import create_app
from jobagent.connectors.base import Connector, SourceInfo
from jobagent.core import App
from jobagent.models import FetchResult, RawJob
from tests.conftest import LONG_DESC
from tests.test_resume_matching import RESUME, make_docx

TOKEN = "test-token"


class FakeSource(Connector):
    def __init__(self, sid, jobs=None, fail=False, delay=0):
        self.info = SourceInfo(id=sid, name=sid, category="job_board", access_method="fake", website="", description="")
        self.jobs = jobs or []
        self.fail = fail
        self.delay = delay
        self.calls = 0

    async def fetch(self, ctx):
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise RuntimeError("boom: source exploded")
        return FetchResult(jobs=[RawJob(**j) for j in self.jobs])


JOBS_A = [dict(source="fake_a", source_job_id="1", title="Frontend Developer", company="Acme", location="Bengaluru, India",
               url="https://acme.example/jobs/1", description=LONG_DESC),
          dict(source="fake_a", source_job_id="2", title="React Developer", company="Beta", location="Remote",
               url="https://beta.example/jobs/2", description=LONG_DESC.replace("customer dashboard", "trading terminal") + " Remote-first team.")]
JOBS_B = [dict(source="fake_b", source_job_id="x9", title="Front End Developer", company="ACME Inc", location="Bangalore",
               url="https://aggregator.example/x9", apply_url="https://acme.example/jobs/1?utm_source=agg", description=LONG_DESC)]


@pytest.fixture
def client(paths):
    holder = {}

    def factory():
        app = App(paths, use_keyring=False)
        fa, fb, fc = FakeSource("fake_a", JOBS_A), FakeSource("fake_b", JOBS_B), FakeSource("fake_broken", fail=True)
        app.connectors = {"fake_a": fa, "fake_b": fb, "fake_broken": fc}
        from jobagent.services.sources import ensure_sources

        ensure_sources(app.db, app.connectors)
        app.db.execute("UPDATE sources SET enabled = 1")
        app.db.set_setting("company_research_per_scan", 0)  # no real network in tests
        holder["app"] = app
        return app

    api = create_app(factory, TOKEN)
    with TestClient(api, headers={"X-Agent-Token": TOKEN}) as c:
        c.app_ctx = holder["app"]
        yield c


def wait_scan(c, timeout=20):
    import time

    t0 = time.time()
    while time.time() - t0 < timeout:
        if not c.get("/api/scans/current").json()["running"]:
            return
        time.sleep(0.1)
    raise AssertionError("scan did not finish")


def test_auth_required(client):
    r = client.get("/api/dashboard", headers={"X-Agent-Token": "wrong"})
    assert r.status_code == 401


def test_full_flow(client, paths):
    # resume upload -> profile
    r = client.post("/api/resumes", files={"file": ("cv.docx", make_docx(RESUME), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")})
    assert r.status_code == 200, r.text
    assert r.json()["activated"]
    prof = client.get("/api/profile").json()["profile"]
    assert "React" in prof["skills"]
    assert prof["locations"]["countries"] == ["IN"]  # detected from the resume header (Bengaluru)
    prof["target_roles"] = [{"title": "Frontend Developer", "enabled": True}, {"title": "React Developer", "enabled": True}]
    prof["locations"] = {"countries": ["IN"], "cities": [], "remote": "my_countries"}
    prof["skills"].append("TypeScript")
    upd = client.put(f"/api/profiles/{prof['_id']}", json=prof).json()
    assert upd["user_edited"] and upd["_version"] == 2

    # empty dashboard has real zeros
    d = client.get("/api/dashboard").json()
    assert d["stats"]["total_jobs"] == 0

    # scan 1: fake_a (2 jobs), fake_b (same job as acme/1), fake_broken fails -> isolated
    r = client.post("/api/scans", json={})
    assert r.status_code == 200
    wait_scan(client)
    scans = client.get("/api/scans").json()
    assert scans[0]["status"] == "partial" and scans[0]["errors"] == 1
    assert scans[0]["new_jobs"] == 2 and scans[0]["duplicates"] == 1
    jobs = client.get("/api/jobs").json()
    assert jobs["total"] == 2
    acme = next(j for j in jobs["items"] if j["company_name"].lower().startswith("acme"))
    assert acme["source_count"] == 2 and acme["match_score"] is not None
    detail = client.get(f"/api/jobs/{acme['id']}").json()
    assert detail["match"]["matched_skills"] and len(detail["sources"]) == 2
    src = {s["id"]: s for s in client.get("/api/sources").json()}
    assert src["fake_broken"]["status"] == "failing" and "boom" in src["fake_broken"]["last_error"]
    assert src["fake_a"]["status"] == "working"

    # application tracking
    a = client.post("/api/applications", json={"job_id": acme["id"], "status": "applied"}).json()
    client.put(f"/api/applications/{a['id']}", json={"notes": "Referred by Ravi", "status": "interview", "interview_at": "2027-01-05T10:00"})

    # notifications: new jobs only once
    n1 = client.get("/api/notifications").json()["items"]

    # scan 2: nothing new, applications untouched, no new "new job" notifications
    client.app_ctx.db.execute("UPDATE sources SET last_success_at = NULL")
    client.post("/api/scans", json={})
    wait_scan(client)
    s2 = client.get("/api/scans").json()[0]
    assert s2["new_jobs"] == 0 and s2["duplicates"] == 3
    assert client.get("/api/jobs").json()["total"] == 2
    app_row = client.get("/api/applications").json()[0]
    assert app_row["status"] == "interview" and app_row["notes"] == "Referred by Ravi"
    n2 = client.get("/api/notifications").json()["items"]
    assert len([n for n in n2 if n["type"] in ("new_jobs", "high_match")]) == len([n for n in n1 if n["type"] in ("new_jobs", "high_match")])

    # export -> wipe -> import restores jobs + applications without duplicates
    exp = client.app_ctx.paths.root / "exp.json"
    from jobagent.services.backup import export_json

    exp.write_bytes(export_json(client.app_ctx.db))
    assert client.delete("/api/data/jobs?confirm=DELETE").status_code == 200
    assert client.get("/api/jobs").json()["total"] == 0
    r = client.post("/api/import/json", files={"file": ("e.json", exp.read_bytes(), "application/json")})
    assert r.status_code == 200, r.text
    assert client.get("/api/jobs?include_closed=true").json()["total"] == 2
    r = client.post("/api/import/json", files={"file": ("e.json", exp.read_bytes(), "application/json")})
    assert client.get("/api/jobs?include_closed=true").json()["total"] == 2
    assert client.get("/api/applications").json()[0]["notes"] == "Referred by Ravi"

    # backup -> delete -> restore
    b = client.post("/api/backup").json()
    client.delete("/api/data/applications?confirm=DELETE")
    assert client.get("/api/applications").json() == []
    r = client.post("/api/restore", data={"path": b["path"]})
    assert r.status_code == 200, r.text
    assert client.get("/api/applications").json()[0]["status"] == "interview"
    assert client.get("/api/profile").json()["profile"]["user_edited"]


def test_scan_requires_profile(client):
    r = client.post("/api/scans", json={})
    assert r.status_code == 400


def test_import_text_and_url_linkedin(client):
    r = client.post("/api/import/url", json={"url": "https://www.linkedin.com/posts/jane_hiring-activity-7140000000000000001-x"})
    assert r.status_code == 422 and r.json()["needs_text"]
    r = client.post("/api/import/text", json={"url": "https://www.linkedin.com/posts/jane_hiring-activity-7140000000000000001-x",
                                              "text": "We're hiring a QA Engineer at Delta! 2+ years, Selenium. Email careers@delta.io"})
    assert r.status_code == 200 and r.json()["new"] == 1
    jid = r.json()["jobs"][0]["id"]
    d = client.get(f"/api/jobs/{jid}").json()
    assert d["kind"] == "post" and d["sources"][0]["url"].startswith("https://www.linkedin.com/posts/")
    assert any(c["email"] == "careers@delta.io" and c["verification"] == "publicly_listed" for c in d["contacts"])
    r = client.post("/api/import/text", json={"url": "https://www.linkedin.com/posts/jane_hiring-activity-7140000000000000001-x?utm_source=share",
                                              "text": "We're hiring a QA Engineer at Delta! 2+ years, Selenium. Email careers@delta.io"})
    assert r.json()["new"] == 0


def test_ai_unavailable_falls_back(client):
    client.put("/api/settings", json={"ai": {"provider": "ollama", "base_url": "http://127.0.0.1:9", "model": "qwen2.5:3b"}})
    r = client.post("/api/resumes", files={"file": ("cv.docx", make_docx(RESUME), "application/octet-stream")})
    assert r.status_code == 200
    body = r.json()
    assert body["method"] == "algorithmic" and "unavailable" in (body["note"] or "")
    st = client.get("/api/ai/status").json()
    assert st["provider"]["available"] is False and st["hardware"]["recommendations"]


def test_external_ai_requires_consent(client):
    client.put("/api/settings", json={"ai": {"provider": "openai_compatible", "base_url": "https://api.example.com/v1", "model": "m"}})
    assert client.get("/api/bootstrap").json()["ai_enabled"] is False


def test_concurrent_scan_rejected(client):
    client.post("/api/resumes", files={"file": ("cv.docx", make_docx(RESUME), "application/octet-stream")})
    client.app_ctx.connectors["fake_a"].delay = 1.5
    assert client.post("/api/scans", json={}).status_code == 200
    assert client.post("/api/scans", json={}).status_code == 409
    wait_scan(client)


def test_resume_too_big_or_wrong_type(client):
    r = client.post("/api/resumes", files={"file": ("cv.txt", io.BytesIO(b"hello world").read(), "text/plain")})
    assert r.status_code == 400


def test_new_resume_keeps_job_search_basics(client):
    client.post("/api/resumes", files={"file": ("cv.docx", make_docx(RESUME), "application/octet-stream")})
    prof = client.get("/api/profile").json()["profile"]
    prof.update(target_roles=[{"title": "Product Manager", "enabled": True}], total_experience_years=4, avoid_internships=True,
                locations={"countries": ["AE"], "cities": ["Dubai"], "remote": "none"})
    client.put(f"/api/profiles/{prof['_id']}", json=prof)
    # upload a different resume version: basics must NOT reset
    r = client.post("/api/resumes", files={"file": ("cv2.docx", make_docx(RESUME.replace("Priya", "Priyanka")), "application/octet-stream")})
    assert r.json()["activated"]
    new = client.get("/api/profile").json()["profile"]
    assert new["_id"] != prof["_id"] and new["name"].startswith("Priyanka")
    assert [t["title"] for t in new["target_roles"]] == ["Product Manager"]
    assert new["locations"]["countries"] == ["AE"] and new["locations"]["cities"] == ["Dubai"]
    assert new["total_experience_years"] == 4 and new["avoid_internships"] is True
    assert client.get("/api/bootstrap").json()["basics_missing"] == []


def test_discover_shows_only_profile_matching_jobs(client):
    import time

    client.post("/api/resumes", files={"file": ("cv.docx", make_docx(RESUME), "application/octet-stream")})
    prof = client.get("/api/profile").json()["profile"]
    prof.update(target_roles=[{"title": "Frontend Developer", "enabled": True}, {"title": "React Developer", "enabled": True}],
                locations={"countries": ["IN"], "remote": "my_countries"})
    client.put(f"/api/profiles/{prof['_id']}", json=prof)
    client.post("/api/scans", json={})
    wait_scan(client)
    assert client.get("/api/jobs").json()["total"] == 2
    assert client.get("/api/jobs?profile_only=true").json()["total"] == 2   # Bengaluru job + remote job open to India

    # switching remote off re-evaluates jobs already found: the remote one is hidden, nothing is deleted
    prof = client.get("/api/profile").json()["profile"]
    prof["locations"] = {"countries": ["IN"], "remote": "none"}
    client.put(f"/api/profiles/{prof['_id']}", json=prof)
    for _ in range(50):
        if client.get("/api/jobs?profile_only=true").json()["total"] == 1:
            break
        time.sleep(0.1)
    mine = client.get("/api/jobs?profile_only=true").json()
    assert mine["total"] == 1 and mine["items"][0]["company_name"].lower().startswith("acme")
    assert client.get("/api/jobs").json()["total"] == 2

    # titles decide: removing React Developer hides nothing else, adding only Sales Manager hides both
    prof = client.get("/api/profile").json()["profile"]
    prof["target_roles"] = [{"title": "Sales Manager", "enabled": True}]
    client.put(f"/api/profiles/{prof['_id']}", json=prof)
    for _ in range(50):
        if client.get("/api/jobs?profile_only=true").json()["total"] == 0:
            break
        time.sleep(0.1)
    assert client.get("/api/jobs?profile_only=true").json()["total"] == 0
