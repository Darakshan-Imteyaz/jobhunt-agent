"""Connector parsing tests with mocked HTTP (no network)."""
import httpx
import pytest
import respx

from jobagent.connectors.ats import Greenhouse, Lever
from jobagent.connectors.base import FetchContext
from jobagent.connectors.boards import Remotive, parse_hn_comment
from jobagent.connectors.imports import find_jobpostings, import_email_file, jobposting_to_raw
from jobagent.connectors.linkedin import parse_job_result, parse_post_result
from jobagent.connectors.search import detect_ats
from jobagent.util.http import Http


@pytest.fixture
async def http():
    h = Http(per_host_interval=0, retries=0)
    yield h
    await h.aclose()


def ctx(http, **kw):
    base = dict(http=http, roles=["Frontend Developer"], prefs={}, config={"use_seed_boards": False, "boards": [{"token": "acme", "name": "Acme"}]},
                credentials={})
    base.update(kw)
    return FetchContext(**base)


@respx.mock
async def test_greenhouse(http):
    respx.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs").mock(return_value=httpx.Response(200, json={"jobs": [
        {"id": 1, "title": "Frontend Developer", "absolute_url": "https://boards.greenhouse.io/acme/jobs/1", "location": {"name": "Remote"},
         "updated_at": "2026-12-01T00:00:00Z", "requisition_id": "R-1", "company_name": "Acme"},
        {"id": 2, "title": "Account Executive", "absolute_url": "https://boards.greenhouse.io/acme/jobs/2", "location": {"name": "NYC"}},
    ]}))
    respx.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs/1").mock(return_value=httpx.Response(200, json={"content": "&lt;p&gt;React&lt;/p&gt;"}))
    res = await Greenhouse().fetch(ctx(http))
    assert [j.title for j in res.jobs] == ["Frontend Developer"]
    assert res.board_listings == {"acme": {"acme:1", "acme:2"}}  # irrelevant jobs still count as listed
    assert res.jobs[0].requisition_id == "R-1" and res.jobs[0].board == "acme"


@respx.mock
async def test_board_failure_is_isolated(http):
    respx.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs").mock(return_value=httpx.Response(404))
    respx.get("https://boards-api.greenhouse.io/v1/boards/beta/jobs").mock(return_value=httpx.Response(200, json={"jobs": []}))
    c = ctx(http, config={"use_seed_boards": False, "boards": ["acme", "beta"]})
    res = await Greenhouse().fetch(c)
    assert res.status == "partial" and "beta" in res.board_listings or res.board_listings == {}
    assert any("acme" in w for w in res.warnings)


@respx.mock
async def test_lever(http):
    respx.get("https://api.lever.co/v0/postings/acme?mode=json").mock(return_value=httpx.Response(200, json=[
        {"id": "abc", "text": "Frontend Developer", "hostedUrl": "https://jobs.lever.co/acme/abc", "applyUrl": "https://jobs.lever.co/acme/abc/apply",
         "categories": {"location": "Pune", "commitment": "Full-time", "team": "Eng"}, "descriptionPlain": "Build UIs", "lists": [],
         "workplaceType": "hybrid", "createdAt": 1797000000000}]))
    res = await Lever().fetch(ctx(http))
    j = res.jobs[0]
    assert j.work_mode == "hybrid" and j.employment_type == "Full-time" and j.posted_at == 1797000000000


@respx.mock
async def test_remotive(http):
    respx.get("https://remotive.com/api/remote-jobs").mock(return_value=httpx.Response(200, json={"jobs": [
        {"id": 5, "url": "https://remotive.com/remote-jobs/x-5", "title": "Senior Frontend Engineer", "company_name": "Zed",
         "candidate_required_location": "Europe", "description": "<p>Vue</p>", "publication_date": "2026-12-20T10:00:00", "job_type": "full_time", "tags": []}]}))
    res = await Remotive().fetch(ctx(http))
    assert res.jobs[0].location == "Remote (Europe)" and res.jobs[0].work_mode == "remote"


def test_hn_comment():
    j = parse_hn_comment({"objectID": "999", "comment_text": "Acme Corp | Senior Frontend Engineer | Remote (US) | Full-time | https://acme.io/jobs<p>We build things.",
                          "created_at": "2026-12-01T00:00:00Z"}, "1")
    assert j.company == "Acme Corp" and j.title == "Senior Frontend Engineer" and "Remote" in j.location
    assert j.url == "https://news.ycombinator.com/item?id=999"


def test_linkedin_search_parsing():
    j = parse_job_result("https://in.linkedin.com/jobs/view/frontend-developer-at-acme-3812345678?trk=x",
                         "Acme hiring Frontend Developer in Bengaluru, Karnataka, India | LinkedIn", "Posted 2 days ago", "linkedin_search")
    assert j.company == "Acme" and j.title == "Frontend Developer" and j.location.startswith("Bengaluru")
    assert j.url == "https://www.linkedin.com/jobs/view/3812345678/" and j.live_listing is False
    p = parse_post_result("https://www.linkedin.com/posts/rahul-k_hiring-reactjs-activity-7150000000000000000-xyz",
                          "Rahul K on LinkedIn: #hiring React Developer at Finly, Pune", "We're hiring a React Developer at Finly, Pune. Send CV to jobs@finly.in",
                          "linkedin_search", ["React Developer"])
    assert p.kind == "post" and p.author_name == "Rahul K" and p.author_url == "https://www.linkedin.com/in/rahul-k"
    assert parse_post_result("https://www.linkedin.com/posts/x_y-activity-1-a", "Nice article", "about cats", "s", []) is None


def test_detect_ats():
    assert detect_ats("https://boards.greenhouse.io/stripe/jobs/123") == ("greenhouse", "stripe")
    assert detect_ats("https://job-boards.greenhouse.io/figma/jobs/1") == ("greenhouse", "figma")
    assert detect_ats("https://jobs.lever.co/palantir/abc") == ("lever", "palantir")
    assert detect_ats("https://jobs.ashbyhq.com/ramp/uuid") == ("ashby", "ramp")
    assert detect_ats("https://example.com/careers") is None


def test_jsonld_jobposting():
    html = """<script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"JobPosting","title":"QA Engineer",
    "hiringOrganization":{"@type":"Organization","name":"Beta GmbH","sameAs":"https://beta.de"},"datePosted":"2026-12-01",
    "validThrough":"2027-01-31","employmentType":"FULL_TIME","jobLocation":{"@type":"Place","address":{"addressLocality":"Berlin","addressCountry":"DE"}},
    "baseSalary":{"currency":"EUR","value":{"minValue":50000,"maxValue":65000,"unitText":"YEAR"}},"description":"<p>Selenium</p>"}]}</script>"""
    posts = find_jobpostings(html)
    j = jobposting_to_raw(posts[0], "https://beta.de/jobs/qa", "url_import")
    assert j.title == "QA Engineer" and j.company == "Beta GmbH" and j.location == "Berlin, DE"
    assert j.salary_min == 50000 and j.salary_currency == "EUR" and j.salary_period == "year"


def test_email_alert_import():
    eml = b"""From: LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>
To: me@example.com
Subject: 3 new jobs for Frontend Developer
Date: Mon, 21 Dec 2026 09:00:00 +0000
MIME-Version: 1.0
Content-Type: text/html; charset=utf-8

<html><body>
<table><tr><td><a href="https://www.linkedin.com/comm/jobs/view/3901234567/?trackingId=abc">Frontend Developer</a>
<p>Acme Corp &middot; Bengaluru, Karnataka, India</p></td></tr>
<tr><td><a href="https://www.linkedin.com/comm/jobs/view/3907654321/?trackingId=def">React Engineer</a>
<p>Beta Labs &middot; Remote</p></td></tr>
<tr><td><a href="https://www.naukri.com/job-listings-ui-developer-gamma-pune-2-to-4-years-221224012345?src=alert">UI Developer</a>
<p>Gamma Pvt Ltd</p><p>Pune</p></td></tr>
<tr><td><a href="https://www.linkedin.com/comm/jobs/view/3901234567/">View job</a></td></tr>
</table></body></html>
"""
    jobs = import_email_file(eml, "alert.eml")
    by_title = {j.title: j for j in jobs}
    assert set(by_title) == {"Frontend Developer", "React Engineer", "UI Developer"}
    fe = by_title["Frontend Developer"]
    assert fe.company == "Acme Corp" and fe.location.startswith("Bengaluru")
    assert fe.url == "https://www.linkedin.com/jobs/view/3901234567/" and fe.source_job_id == "li-job:3901234567"
    assert by_title["UI Developer"].source == "email_naukri"
