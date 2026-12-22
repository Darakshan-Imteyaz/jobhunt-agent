from jobagent.dedup.normalize import clean_url, company_key, parse_location, title_key, url_key
from jobagent.nlp.extract import (
    detect_employment_type,
    detect_work_mode,
    extract_experience,
    extract_requisition_id,
    extract_salary,
    extract_skills,
    job_skill_breakdown,
)


def test_url_key_strips_tracking():
    a = url_key("https://www.example.com/jobs/123/?utm_source=x&utm_medium=y&ref=abc&gclid=1")
    b = url_key("http://example.com/jobs/123")
    assert a == b == "example.com/jobs/123"


def test_url_key_keeps_identity_params():
    assert url_key("https://boards.greenhouse.io/acme?gh_jid=42&utm_source=li") == "boards.greenhouse.io/acme?gh_jid=42"
    assert url_key("https://in.indeed.com/viewjob?jk=abc123&from=serp&tk=1") == "indeed.com/viewjob?jk=abc123"


def test_linkedin_url_variants_collapse():
    v = [
        "https://www.linkedin.com/jobs/view/3812345678/?trackingId=abc&refId=x",
        "https://in.linkedin.com/jobs/view/frontend-developer-at-acme-3812345678",
        "https://www.linkedin.com/comm/jobs/view/3812345678?alertAction=x",
        "https://www.linkedin.com/jobs/search/?currentJobId=3812345678&keywords=react",
    ]
    assert {url_key(u) for u in v} == {"linkedin.com/jobs/view/3812345678"}
    assert url_key("https://www.linkedin.com/posts/jane-doe_hiring-react-activity-7140000000000000000-AbCd") == "linkedin.com/activity/7140000000000000000"


def test_clean_url():
    assert clean_url("https://x.com/a?utm_campaign=1&id=5") == "https://x.com/a?id=5"


def test_company_key():
    assert company_key("Acme Inc.") == company_key("ACME Technologies Pvt Ltd") == company_key("acme")
    assert company_key("Isar Aerospace") == company_key("isaraerospace")
    assert company_key("Tata Consultancy Services") != company_key("Tata Motors")


def test_title_key():
    assert title_key("Sr. React.js Developer (m/f/d) - Remote") == title_key("Senior React Developer")
    assert title_key("Front-End Engineer") == "frontend engineer"


def test_parse_location():
    loc = parse_location("Bengaluru, Karnataka, India")
    assert loc["city"] == "bangalore" and loc["country"] == "IN"
    loc = parse_location("Remote - Germany")
    assert loc["remote"] and loc["country"] == "DE"
    assert parse_location("San Francisco, CA")["country"] == "US"


def test_experience_extraction():
    assert extract_experience("Requires 2-4 years of experience in React") == (2.0, 4.0)
    assert extract_experience("Minimum 3+ years experience") == (3.0, None)
    assert extract_experience("Freshers welcome!") == (0.0, 1.0)
    assert extract_experience("We were founded 10 years ago. You need 1 to 2 yrs of experience") == (1.0, 2.0)


def test_salary_extraction():
    s = extract_salary("Salary: ₹6 - 10 LPA")
    assert s["currency"] == "INR" and s["min"] == 600000 and s["max"] == 1000000
    s = extract_salary("$120k - $150k per year")
    assert s["min"] == 120000 and s["max"] == 150000 and s["currency"] == "USD"
    assert extract_salary("2-3 years of experience") is None


def test_skills_and_sections():
    from tests.conftest import LONG_DESC

    br = job_skill_breakdown(LONG_DESC)
    assert "React" in br["required"] and "TypeScript" in br["required"]
    assert "Next.js" in br["preferred"] and "GraphQL" in br["preferred"]
    assert "Go" not in extract_skills("Go-to-market strategy and let's go live")
    assert "Go" in extract_skills("Languages: Python, Go, Rust")
    assert "C++" in extract_skills("C++ and Java")


def test_work_mode_employment_req():
    assert detect_work_mode("React Dev", "Remote, India") == "remote"
    assert detect_work_mode("Engineer", "Pune (Hybrid)") == "hybrid"
    assert detect_employment_type("Frontend Intern") == "internship"
    assert detect_employment_type("Dev", hint="Full-time") == "full_time"
    assert extract_requisition_id("Job ID: R-123456. Apply now") == "R-123456"
