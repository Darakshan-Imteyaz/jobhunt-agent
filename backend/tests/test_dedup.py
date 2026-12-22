"""Duplicate-prevention tests (requirement §10)."""
import threading
from datetime import datetime, timedelta, timezone

from jobagent.db import Database
from jobagent.dedup.engine import Ingestor, merge_jobs, split_source
from jobagent.pipeline.normalize import normalize
from tests.conftest import LONG_DESC, raw


def ingest(db, r, scan_id=None):
    return Ingestor(db).ingest(normalize(r), scan_id)


def count(db, table="jobs"):
    return db.scalar(f"SELECT COUNT(*) FROM {table}")


def test_same_job_same_source_twice(db):
    a = ingest(db, raw())
    b = ingest(db, raw())
    assert a.outcome == "new" and b.outcome in ("duplicate", "updated")
    assert a.job_id == b.job_id and count(db) == 1 and count(db, "job_sources") == 1


def test_same_job_across_sources_creates_one_canonical_record(db):
    a = ingest(db, raw())
    li = ingest(db, raw(source="linkedin_search", source_job_id="li-job:3812345678", url="https://www.linkedin.com/jobs/view/3812345678/",
                        apply_url=None, company="Acme Inc.", title="Front-End Developer", description="Acme is hiring a Front-End Developer",
                        completeness="partial", live_listing=False))
    rm = ingest(db, raw(source="remotive", source_job_id="9988", url="https://remotive.com/remote-jobs/software-dev/frontend-9988",
                        apply_url="https://boards.greenhouse.io/acme/jobs/1?gh_src=remotive", company="ACME"))
    official = ingest(db, raw(source="company_careers", source_job_id="acme.com/careers/frontend",
                              url="https://acme.com/careers/frontend-developer", apply_url="https://acme.com/careers/frontend-developer",
                              description=LONG_DESC + "\nEqual opportunity employer."))
    assert li.job_id == rm.job_id == official.job_id == a.job_id
    assert count(db) == 1
    assert count(db, "job_sources") == 4
    assert li.match_type == "fuzzy" and rm.match_type == "url"
    # duplicates never count as new
    assert all(r.outcome != "new" for r in (li, rm, official))


def test_tracking_parameters(db):
    a = ingest(db, raw(source="url_import", source_job_id="x1", url="https://jobs.example.com/p/77?utm_source=newsletter"))
    b = ingest(db, raw(source="email_other", source_job_id="x2", url="https://www.jobs.example.com/p/77/?utm_campaign=c&fbclid=zz"))
    assert a.job_id == b.job_id and b.match_type in ("url", "fuzzy")


def test_slightly_different_titles_merge(db):
    a = ingest(db, raw(title="Sr. React.js Developer", source_job_id="acme:2", url="https://boards.greenhouse.io/acme/jobs/2"))
    b = ingest(db, raw(title="Senior React Developer", source="himalayas", source_job_id="h-2", url="https://himalayas.app/x/2"))
    assert a.job_id == b.job_id


def test_minor_description_change_merges(db):
    a = ingest(db, raw())
    b = ingest(db, raw(source="jobicy", source_job_id="j-1", url="https://jobicy.com/jobs/1",
                       description=LONG_DESC.replace("thousands of small businesses", "many thousands of SMBs") + "\nApply today."))
    assert a.job_id == b.job_id


def test_different_locations_stay_separate(db):
    a = ingest(db, raw())
    b = ingest(db, raw(source_job_id="acme:9", url="https://boards.greenhouse.io/acme/jobs/9", location="Pune, India"))
    assert a.job_id != b.job_id and count(db) == 2


def test_different_requisition_ids_stay_separate(db):
    a = ingest(db, raw(requisition_id="REQ-1001"))
    b = ingest(db, raw(source_job_id="acme:3", url="https://boards.greenhouse.io/acme/jobs/3", requisition_id="REQ-1002"))
    assert a.job_id != b.job_id


def test_same_requisition_id_merges_across_sources(db):
    a = ingest(db, raw(requisition_id="R-55555"))
    b = ingest(db, raw(source="adzuna", source_job_id="adz-1", url="https://adzuna.com/x/1", title="Frontend Engineer",
                       description="Short snippet. Job ID: R-55555", completeness="partial"))
    assert a.job_id == b.job_id


def test_different_vacancies_same_company_same_title(db):
    other = """Frontend Developer for our internal logistics tooling team.
You will maintain warehouse management screens written in Angular and work closely with operations staff on barcode
scanning hardware integrations, legacy SOAP services and on-premise deployment to distribution centres across the region.
Requirements: Angular, RxJS, SOAP, Windows Server. Shift-based on-call rotation required. Travel to warehouses monthly."""
    a = ingest(db, raw())
    b = ingest(db, raw(source_job_id="acme:4", url="https://boards.greenhouse.io/acme/jobs/4", description=other))
    assert a.job_id != b.job_id


def test_different_experience_levels_and_employment_types(db):
    a = ingest(db, raw(title="Senior Frontend Developer", employment_type="Full-time"))
    b = ingest(db, raw(title="Junior Frontend Developer", source_job_id="acme:5", url="https://boards.greenhouse.io/acme/jobs/5"))
    c = ingest(db, raw(title="Senior Frontend Developer", source_job_id="acme:6", url="https://boards.greenhouse.io/acme/jobs/6",
                       employment_type="Contract"))
    assert len({a.job_id, b.job_id, c.job_id}) == 3


def test_repeated_scans_are_idempotent(db):
    jobs = [raw(source_job_id=f"acme:{i}", url=f"https://boards.greenhouse.io/acme/jobs/{i}", title=t, location=l)
            for i, (t, l) in enumerate([("Frontend Developer", "Bengaluru"), ("Backend Developer", "Bengaluru"), ("Data Analyst", "Pune")], 10)]
    first = [ingest(db, j, scan_id=1).outcome for j in jobs]
    for scan in range(2, 6):
        outs = [ingest(db, j, scan_id=scan).outcome for j in jobs]
        assert "new" not in outs
    assert first.count("new") == 3 and count(db) == 3 and count(db, "job_sources") == 3


def test_concurrent_ingestion_no_duplicates(paths):
    db = Database(paths.db)
    jobs = [raw(source_job_id=f"acme:{i}", url=f"https://boards.greenhouse.io/acme/jobs/{i}", title=f"Role {i} Engineer",
                description=" ".join(f"topic{i}x{k} detail{i}y{k}" for k in range(60))) for i in range(30)]
    errors = []

    def worker():
        try:
            ing = Ingestor(db)
            for j in jobs:
                ing.ingest(normalize(j))
        except Exception as e:  # pragma: no cover
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert count(db) == 30 and count(db, "job_sources") == 30
    db.close()


def test_persistence_across_restart(paths):
    db = Database(paths.db)
    first = ingest(db, raw())
    db.close()
    db2 = Database(paths.db)
    again = ingest(db2, raw())
    assert again.outcome != "new" and again.job_id == first.job_id
    db2.close()


def _close(db, job_id, days_ago):
    ts = (datetime.now(timezone.utc) - timedelta(days=days_ago)).replace(microsecond=0).isoformat()
    db.update("jobs", job_id, {"status": "closed", "status_changed_at": ts})


def test_closed_job_relisted_with_same_id_is_reactivated(db):
    a = ingest(db, raw())
    _close(db, a.job_id, 2)
    b = ingest(db, raw())
    assert b.job_id == a.job_id and b.outcome != "new"
    assert db.scalar("SELECT status FROM jobs WHERE id = ?", (a.job_id,)) == "active"


def test_closed_job_similar_listing_long_after_is_new_vacancy(db):
    a = ingest(db, raw())
    _close(db, a.job_id, 45)
    b = ingest(db, raw(source_job_id="acme:77", url="https://boards.greenhouse.io/acme/jobs/77"))
    assert b.outcome == "reopened_new" and b.job_id != a.job_id
    assert db.scalar("SELECT previous_job_id FROM jobs WHERE id = ?", (b.job_id,)) == a.job_id


def test_closed_job_similar_listing_soon_after_needs_verification(db):
    a = ingest(db, raw())
    _close(db, a.job_id, 3)
    b = ingest(db, raw(source="remotive", source_job_id="r-1", url="https://remotive.com/x/1"))
    assert b.job_id == a.job_id
    assert db.scalar("SELECT status FROM jobs WHERE id = ?", (a.job_id,)) == "requires_verification"


def test_linkedin_post_found_twice(db):
    url = "https://www.linkedin.com/posts/jane-doe_hiring-react-activity-7140000000000000000-AbCd"
    from jobagent.connectors.imports import import_text
    from jobagent.connectors.linkedin import parse_post_result

    p1 = parse_post_result(url, "Jane Doe on LinkedIn: We're hiring a React Developer at Acme!", "We're hiring a React Developer at Acme! DM me.",
                           "linkedin_search", ["React Developer"])
    a = Ingestor(db).ingest(normalize(p1))
    p2 = import_text("We're hiring a React Developer at Acme! DM me. Bangalore, 2+ years.", url=url + "?utm_source=share")
    b = Ingestor(db).ingest(normalize(p2))
    assert a.job_id == b.job_id
    assert db.scalar("SELECT kind FROM jobs WHERE id = ?", (a.job_id,)) == "post"


def test_merge_and_split_manual(db):
    a = ingest(db, raw())
    b = ingest(db, raw(source_job_id="acme:8", url="https://boards.greenhouse.io/acme/jobs/8", location="Pune"))
    merge_jobs(db, a.job_id, b.job_id)
    assert count(db) == 1 and count(db, "job_sources") == 2
    sid = db.scalar("SELECT id FROM job_sources WHERE source_job_id = 'acme:8'")
    new_id = split_source(db, sid)
    assert new_id != a.job_id and count(db) == 2


def test_duplicate_does_not_overwrite_user_application(db):
    a = ingest(db, raw())
    db.insert("applications", {"job_id": a.job_id, "status": "interview", "notes": "Round 2 on Friday", "created_at": "x", "updated_at": "x"})
    for _ in range(3):
        ingest(db, raw(description=LONG_DESC + "\nUpdated benefits section with more details about perks and learning budget."))
    app = db.one("SELECT * FROM applications WHERE job_id = ?", (a.job_id,))
    assert app["status"] == "interview" and app["notes"] == "Round 2 on Friday"
