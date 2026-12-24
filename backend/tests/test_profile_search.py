"""v0.3: profile-driven search — job titles first, strict region, ±1 year experience, internship exclusion,
complete skill extraction, and profile basics that survive a new resume upload."""
from jobagent.matching.scorer import Scorer, is_internship, passes_filters, profile_match, title_matches
from jobagent.resume.parser import parse_resume, skills_from_list
from jobagent.services.search_profiles import basics_missing, effective_prefs, normalize_prefs


def test_title_matching_is_strict_but_understands_wording():
    assert title_matches("Senior Front-End Engineer (React)", ["Frontend Developer"])
    assert title_matches("Human Resources Executive", ["HR Executive"])
    assert title_matches("Talent Acquisition Specialist", ["HR Executive"])
    assert title_matches("Business Data Analyst", ["Data Analyst"])
    assert not title_matches("Backend Developer", ["Frontend Developer"])
    assert not title_matches("Account Executive", ["HR Executive"])
    assert not title_matches("Data Scientist", ["Data Analyst"])
    assert not title_matches("Financial Analyst", ["Data Analyst"])
    # titles the user adds are what decide — not the skills on the resume
    assert title_matches("Sales Manager - North India", ["Sales Manager"])
    assert not title_matches("Frontend Developer", ["Sales Manager"])


def test_internship_detection_and_synonyms():
    for t in ["Software Engineering Intern", "Graduate Trainee - Finance", "Apprentice Electrician", "Summer Analyst 2027",
              "Marketing Internship", "Werkstudent Data (m/w/d)", "Co-op Software Developer"]:
        assert is_internship(t), t
    for t in ["Internal Auditor", "International Sales Manager", "HR Executive", "Early Stage Investor"]:
        assert not is_internship(t), t
    assert is_internship("Analyst", "internship")


def prefs_for(**loc):
    profile = {"target_roles": [{"title": "Data Analyst", "enabled": True}], "total_experience_years": 2,
               "locations": {"countries": [], "cities": [], "remote": "my_countries", **loc}, "avoid_internships": True}
    return effective_prefs(normalize_prefs({}), profile), profile


def test_effective_prefs_come_from_the_profile():
    p, _ = prefs_for(countries=["IN"])
    assert p["roles"] == ["Data Analyst"]
    assert p["locations"] == {"worldwide": False, "countries": ["IN"], "cities": [], "remote_scope": "countries"}
    assert p["experience"]["preset"] == "mine"
    assert p["exclude_internships"] is True
    # a saved search can still override the profile
    own = effective_prefs(normalize_prefs({"roles": ["Business Analyst"], "locations": {"countries": ["AE"]}}), _)
    assert own["roles"] == ["Business Analyst"] and own["locations"]["countries"] == ["AE"]


def test_region_is_strict():
    p, _ = prefs_for(countries=["IN"])
    ok = lambda loc, **kw: passes_filters({"title": "Data Analyst", "location_text": loc, **kw}, p, 2)[0]  # noqa: E731
    assert ok("Pune, Maharashtra, India") and ok("Bengaluru")
    assert not ok("Berlin, Germany")
    assert not ok(None)                      # no location stated → not shown when a region is set
    assert ok("Remote") and ok("Remote (India)")
    assert not ok("Remote (US)")             # remote, but not open to your country

    p, _ = prefs_for(cities=["Pune"])        # a city alone means just that city
    ok = lambda loc: passes_filters({"title": "Data Analyst", "location_text": loc}, p, 2)[0]  # noqa: E731
    assert ok("Pune, India") and not ok("Mumbai, India")
    assert ok("Remote (India)")              # remote open to the city's country

    p, _ = prefs_for(countries=["IN"], remote="none")
    assert not passes_filters({"title": "Data Analyst", "location_text": "Remote (India)", "work_mode": "remote"}, p, 2)[0]


def test_experience_within_one_year():
    p, _ = prefs_for(countries=["IN"])
    ok = lambda mn, mx=None: passes_filters({"title": "Data Analyst", "location_text": "India", "experience_min": mn, "experience_max": mx}, p, 2)[0]  # noqa: E731
    assert ok(3, 5)          # asks 1 year more
    assert ok(1, 1)          # asks 1 year less
    assert ok(None)          # not stated
    assert not ok(4)         # 2 years more
    assert not ok(0, 0.5)    # far below
    sc = Scorer({"total_experience_years": 2, "target_roles": ["Data Analyst"]}, p)
    m = sc.score({"title": "Data Analyst", "experience_min": 3, "experience_max": 4, "skills_json": "{}"})
    exp = next(c for c in m["components"] if c["key"] == "experience")
    assert exp["score"] == 1.0 and "within 1 year" in " ".join(m["strengths"])


def test_profile_match_combines_title_region_experience_internships():
    p, _ = prefs_for(countries=["IN"])
    job = {"title": "Data Analyst", "location_text": "Hyderabad, India", "experience_min": 1, "experience_max": 3}
    assert profile_match(job, p, 2)[0]
    assert not profile_match({**job, "title": "Frontend Developer"}, p, 2)[0]
    assert not profile_match({**job, "title": "Data Analyst Intern"}, p, 2)[0]
    assert not profile_match({**job, "location_text": "London, UK"}, p, 2)[0]


def test_basics_missing():
    assert basics_missing({}) == ["job titles", "region (country or city)", "years of experience"]
    full = {"target_roles": [{"title": "HR Executive", "enabled": True}], "locations": {"cities": ["Pune"]}, "total_experience_years": 1}
    assert basics_missing(full) == []
    assert basics_missing({**full, "locations": {"anywhere": True}}) == []


def test_skills_from_any_list_format():
    got = skills_from_list("Languages: Python, Java\nFrameworks - Django / Flask\nCI/CD, UI/UX (Figma, Adobe XD) | Power BI • Tableau\n"
                           "Proficient in Advanced Excel and SAP FICO, etc.")
    for s in ["Python", "Java", "Django", "Flask", "CI/CD", "UI/UX", "Figma", "Adobe XD", "Power BI", "Tableau", "SAP FICO"]:
        assert s in got, (s, got)
    assert "etc" not in [g.lower() for g in got]


def test_resume_keeps_every_listed_skill_and_detects_location():
    r = parse_resume("""Aisha Khan
Pune, Maharashtra | aisha.k@example.com

WORK EXPERIENCE
HR Executive | Brightpath Consulting
Mar 2023 - Present
Technologies used: MS Excel, Canva

TOOLS & TECHNOLOGIES
HR Systems: Darwinbox, Keka, Zoho People
Recruitment: Sourcing / Screening / Campus Hiring, Boolean search
""")
    skills = r["skills"]["technical"] + r["skills"]["tools"]
    for s in ["Darwinbox", "Keka", "Zoho People", "Boolean search", "Canva", "Excel"]:
        assert s in skills, (s, skills)
    assert r["locations"]["countries"] == ["IN"] and r["locations"]["cities"] == ["Pune"]
    assert r["titles"] == ["HR Executive"]
