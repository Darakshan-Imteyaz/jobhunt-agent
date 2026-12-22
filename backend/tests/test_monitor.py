"""Job status monitoring tests (requirement §11)."""
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx

from jobagent.dedup.engine import Ingestor
from jobagent.pipeline.normalize import normalize
from jobagent.services.monitor import apply_check, check_job, close_missing_from_boards
from jobagent.util.http import Http
from tests.conftest import raw

URL = "https://careers.example.org/jobs/12345-frontend"


def make_job(db, **kw):
    r = raw(source="company_careers", source_job_id="ex:12345", url=URL, company="Example Org", **kw)
    jid = Ingestor(db).ingest(normalize(r)).job_id
    return db.one("SELECT * FROM jobs WHERE id = ?", (jid,)), db.all("SELECT * FROM job_sources WHERE job_id = ?", (jid,))


@pytest.fixture
async def http():
    h = Http(per_host_interval=0, retries=0)
    yield h
    await h.aclose()


def robots_ok(mock):
    mock.get("https://careers.example.org/robots.txt").mock(return_value=httpx.Response(200, text="User-agent: *\nAllow: /"))


@respx.mock
async def test_active_listing(db, http):
    job, srcs = make_job(db)
    robots_ok(respx)
    respx.get(URL).mock(return_value=httpx.Response(200, html="<html><h1>Frontend Developer</h1><p>Apply now</p></html>"))
    chk = await check_job(http, job, srcs)
    assert chk.status == "active" and chk.confidence > 0.5


@respx.mock
async def test_closed_listing_text(db, http):
    job, srcs = make_job(db)
    robots_ok(respx)
    respx.get(URL).mock(return_value=httpx.Response(200, html="<p>This job is no longer accepting applications.</p>"))
    chk = await check_job(http, job, srcs)
    assert chk.status == "closed"
    apply_check(db, job, chk)
    assert db.scalar("SELECT status FROM jobs WHERE id = ?", (job["id"],)) == "closed"
    assert db.scalar("SELECT COUNT(*) FROM job_status_history WHERE job_id = ?", (job["id"],)) >= 2


@respx.mock
async def test_expired_by_valid_through(db, http):
    past = (datetime.now(timezone.utc) - timedelta(days=3)).date().isoformat()
    job, srcs = make_job(db)
    robots_ok(respx)
    respx.get(URL).mock(return_value=httpx.Response(200, html=f'<script type="application/ld+json">{{"@type":"JobPosting","title":"x","validThrough":"{past}"}}</script>'))
    chk = await check_job(http, job, srcs)
    assert chk.status == "expired"


@respx.mock
async def test_broken_url_needs_two_checks(db, http):
    job, srcs = make_job(db)
    robots_ok(respx)
    respx.get(URL).mock(return_value=httpx.Response(404))
    chk = await check_job(http, job, srcs)
    assert chk.status is None and chk.pending_404 == 1
    apply_check(db, job, chk)
    assert db.scalar("SELECT status FROM jobs WHERE id = ?", (job["id"],)) == "active"
    # second check an hour later -> unavailable
    earlier = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(microsecond=0).isoformat()
    db.update("jobs", job["id"], {"status_checked_at": earlier})
    job = db.one("SELECT * FROM jobs WHERE id = ?", (job["id"],))
    chk2 = await check_job(http, job, srcs)
    assert chk2.status == "unavailable"


@respx.mock
async def test_timeout_does_not_change_status(db, http):
    job, srcs = make_job(db)
    robots_ok(respx)
    respx.get(URL).mock(side_effect=httpx.ConnectTimeout("t"))
    chk = await check_job(http, job, srcs)
    assert chk.status is None and chk.result == "timeout"


@respx.mock
async def test_blocked_and_captcha_do_not_change_status(db, http):
    job, srcs = make_job(db)
    robots_ok(respx)
    respx.get(URL).mock(return_value=httpx.Response(403))
    assert (await check_job(http, job, srcs)).status is None
    respx.get(URL).mock(return_value=httpx.Response(200, html="<title>Just a moment...</title> please verify you are human (captcha)"))
    assert (await check_job(http, job, srcs)).status is None


@respx.mock
async def test_auth_required_page(db, http):
    job, srcs = make_job(db)
    robots_ok(respx)
    respx.get(URL).mock(return_value=httpx.Response(401))
    chk = await check_job(http, job, srcs)
    assert chk.status is None and chk.result == "auth"


@respx.mock
async def test_redirect_to_generic_page(db, http):
    job, srcs = make_job(db)
    robots_ok(respx)
    respx.get(URL).mock(return_value=httpx.Response(302, headers={"Location": "https://careers.example.org/careers"}))
    respx.get("https://careers.example.org/careers").mock(return_value=httpx.Response(200, html="<h1>Join us</h1>"))
    chk = await check_job(http, job, srcs)
    assert chk.status == "requires_verification" and chk.result == "redirect"


@respx.mock
async def test_robots_disallow_is_unknown_not_closed(db, http):
    job, srcs = make_job(db)
    respx.get("https://careers.example.org/robots.txt").mock(return_value=httpx.Response(200, text="User-agent: *\nDisallow: /"))
    chk = await check_job(http, job, srcs)
    assert chk.status is None and chk.result == "robots"


async def test_linkedin_only_job_is_not_checked(db, http):
    r = raw(source="linkedin_search", source_job_id="li-job:1", url="https://www.linkedin.com/jobs/view/1234567/", live_listing=False,
            completeness="partial", description="snippet")
    jid = Ingestor(db).ingest(normalize(r)).job_id
    job = db.one("SELECT * FROM jobs WHERE id = ?", (jid,))
    assert job["status"] == "unknown"
    chk = await check_job(http, job, db.all("SELECT * FROM job_sources WHERE job_id = ?", (jid,)))
    assert chk.status is None and chk.result == "restricted"


@respx.mock
async def test_greenhouse_api_check(db, http):
    jid = Ingestor(db).ingest(normalize(raw())).job_id
    job = db.one("SELECT * FROM jobs WHERE id = ?", (jid,))
    srcs = db.all("SELECT * FROM job_sources WHERE job_id = ?", (jid,))
    respx.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs/1").mock(return_value=httpx.Response(404))
    chk = await check_job(http, job, srcs)
    assert chk.status == "closed" and chk.confidence >= 0.9


def test_board_removal_closes_jobs(db):
    for i in (1, 2, 3):
        Ingestor(db).ingest(normalize(raw(source_job_id=f"acme:{i}", url=f"https://boards.greenhouse.io/acme/jobs/{i}",
                                          title=["Data Analyst", "QA Engineer", "Product Manager"][i - 1], board="acme",
                                          description=f"desc {i} " + "unique words " * i)))
    n = close_missing_from_boards(db, "greenhouse", {"acme": {"acme:1", "acme:3"}})
    assert n == 1
    rows = db.all("SELECT js.source_job_id AS k, j.status AS s FROM jobs j JOIN job_sources js ON js.job_id = j.id")
    st = {r["k"]: r["s"] for r in rows}
    assert st["acme:2"] == "closed" and st["acme:1"] == "active"


def test_board_returning_empty_does_not_close_everything(db):
    for i in range(1, 8):
        Ingestor(db).ingest(normalize(raw(source_job_id=f"acme:{i}", url=f"https://boards.greenhouse.io/acme/jobs/{i}",
                                          title=f"Engineer {i} Team{i}", board="acme", location=f"City{i}")))
    assert close_missing_from_boards(db, "greenhouse", {"acme": set()}) == 0
