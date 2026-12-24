"""Location (alias-aware) and experience filters for job lists."""
from jobagent.dedup.engine import Ingestor
from jobagent.matching.scorer import passes_filters
from jobagent.pipeline.normalize import normalize
from jobagent.services.job_filters import experience_clause, location_clause
from jobagent.services.search_profiles import normalize_prefs
from tests.conftest import raw

JOBS = [
    # (title, location, description)
    ("Data Analyst", "Bengaluru, Karnataka, India", "Requires 1-2 years of experience with SQL."),
    ("QA Engineer", "Bangalore, India", "Minimum 5+ years experience in testing."),
    ("Product Manager", "Pune, India", "We are hiring freshers for this role."),
    ("HR Executive", "Gurugram, Haryana, India", "2-4 years experience in recruitment."),
    ("DevOps Engineer", "Remote (India)", "Looking for 3-5 years of experience."),
    ("Marketing Executive", "Berlin, Germany", "Experience requirement is flexible."),
    ("Senior Backend Developer", "Mumbai, India", "Great team, great product."),
]


def seed(db):
    ids = {}
    for i, (t, loc, d) in enumerate(JOBS):
        r = Ingestor(db).ingest(normalize(raw(source_job_id=f"x:{i}", url=f"https://ex.com/jobs/{i}", title=t, location=loc,
                                              company=f"Company {i}", description=d)))
        ids[t] = r.job_id
    return ids


def titles(db, where, params):
    rows = db.all(f"SELECT j.title FROM jobs j WHERE {where}", tuple(params))
    return sorted(r["title"] for r in rows)


def test_city_aliases_match_both_spellings(db):
    seed(db)
    for q in ("Bengaluru", "bangalore", "BLR", "Bangalore Urban"):
        w, p = location_clause(q)
        assert titles(db, w, p) == ["Data Analyst", "QA Engineer"], q
    w, p = location_clause("Gurgaon")
    assert titles(db, w, p) == ["HR Executive"]
    w, p = location_clause("Bombay")
    assert titles(db, w, p) == ["Senior Backend Developer"]


def test_country_and_multiple_places(db):
    seed(db)
    w, p = location_clause("India")
    assert "Marketing Executive" not in titles(db, w, p) and len(titles(db, w, p)) == 6
    w, p = location_clause("Pune, Germany")
    assert titles(db, w, p) == ["Marketing Executive", "Product Manager"]
    w, p = location_clause("remote")
    assert titles(db, w, p) == ["DevOps Engineer"]


def test_experience_presets(db):
    seed(db)
    w, p = experience_clause("1-2", None, include_unknown=False)
    assert titles(db, w, p) == ["Data Analyst", "HR Executive", "Product Manager"]
    w, p = experience_clause("5-8", None, include_unknown=False)
    # 5+ QA, 3-5 DevOps (overlap at 5), Senior Backend via seniority fallback (5+)
    assert titles(db, w, p) == ["DevOps Engineer", "QA Engineer", "Senior Backend Developer"]
    w, p = experience_clause("1-2", None, include_unknown=True)
    assert "Marketing Executive" in titles(db, w, p)


def test_match_my_experience(db):
    seed(db)
    w, p = experience_clause("mine", 1.0, include_unknown=False)
    # 1 year, ±1: fits 1-2, fresher (0-1) and 2-4 (asks 2 = 1 year more); not 5+ or 3-5
    assert titles(db, w, p) == ["Data Analyst", "HR Executive", "Product Manager"]
    w, p = experience_clause("mine", 3.5, include_unknown=False)
    # 3.5 years, ±1: 2-4 and 3-5 fit; 1-2 is more than a year below, 5+ more than a year above
    assert titles(db, w, p) == ["DevOps Engineer", "HR Executive"]
    assert experience_clause("mine", None) == ("", [])


def test_preferences_city_aliases_and_my_experience():
    prefs = normalize_prefs({"locations": {"worldwide": False, "cities": ["Bengaluru", "Gurugram"]},
                             "experience": {"preset": "mine"}})
    assert prefs["locations"]["cities"] == ["bangalore", "gurgaon"]
    ok = lambda loc, **kw: passes_filters({"title": "Analyst", "location_text": loc, **kw}, prefs, my_years=1.0)[0]  # noqa: E731
    assert ok("Bangalore, India") and ok("Bengaluru") and ok("Gurgaon, Haryana")
    assert not ok("Pune, India")
    assert not ok("Bangalore", experience_min=5)
    assert ok("Bangalore", experience_min=1, experience_max=2)
