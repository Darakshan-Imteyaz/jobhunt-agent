"""Resume parsing (PDF + DOCX) and explainable matching."""
import io

import docx
import pytest

from jobagent.matching.scorer import Scorer, passes_filters, title_relevant
from jobagent.resume.extract import ResumeFileError, extract_text
from jobagent.resume.parser import parse_resume
from jobagent.services.profile import profile_from_parsed

RESUME = """Priya Sharma
priya.sharma@example.com | +91 98765 43210 | linkedin.com/in/priya-sharma | Bengaluru

SUMMARY
Frontend developer with hands-on experience building React applications for fintech products.

EXPERIENCE
Frontend Developer | Finly Technologies Pvt Ltd
Jan 2024 - Present
• Built dashboards in React, Redux and TypeScript used by 20k users
• Wrote unit tests with Jest
Web Development Intern - PixelWorks
Jun 2023 - Dec 2023
• Implemented responsive pages with HTML, CSS and JavaScript

SKILLS
JavaScript, React, Redux, HTML, CSS, Git, Figma, REST APIs, Communication, Teamwork

EDUCATION
B.Tech in Computer Science, VIT University, 2023

CERTIFICATIONS
Meta Front-End Developer Certificate

PROJECTS
Expense Tracker
• React + Firebase app for personal budgeting
"""


def make_docx(text: str) -> bytes:
    d = docx.Document()
    for line in text.splitlines():
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def make_pdf(text: str) -> bytes:
    """Minimal valid single-page PDF with Helvetica text (no external libs)."""
    lines = text.splitlines()
    ops = ["BT", "/F1 10 Tf", "12 TL", "40 800 Td"]
    for ln in lines:
        safe = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1", "replace").decode("latin-1")
        ops.append(f"({safe}) Tj T*")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


@pytest.mark.parametrize("maker,name", [(make_docx, "cv.docx"), (make_pdf, "cv.pdf")])
def test_resume_extraction_and_parsing(maker, name):
    kind, text = extract_text(maker(RESUME), name)
    assert kind in ("pdf", "docx")
    p = parse_resume(text)
    assert p["name"] == "Priya Sharma"
    assert p["email"] == "priya.sharma@example.com"
    assert p["links"]["linkedin"]
    for s in ("React", "JavaScript", "Redux", "TypeScript", "Jest"):
        assert s in p["skills"]["technical"], s
    assert "Communication" in p["skills"]["soft"]
    assert p["total_experience_years"] and 1.0 <= p["total_experience_years"] <= 4
    assert p["current_title"] and "Frontend" in p["current_title"]
    assert p["education"] and "B.Tech" in p["education"][0]["degree"]
    titles = [r["title"] for r in p["suggested_roles"]]
    assert "Frontend Developer" in titles or "React Developer" in titles
    assert p["method"] == "algorithmic"


def test_bad_files_rejected():
    with pytest.raises(ResumeFileError):
        extract_text(b"not a resume", "x.pdf")
    with pytest.raises(ResumeFileError):
        extract_text(b"%PDF-", "x.exe")
    with pytest.raises(ResumeFileError):
        extract_text(b"PK\x03\x04garbage", "x.docx")


def profile():
    p = profile_from_parsed(parse_resume(RESUME))
    p["total_experience_years"] = 1.0
    p["seniority"] = "junior"
    p["target_roles"] = [{"title": "Frontend Developer", "enabled": True}, {"title": "React Developer", "enabled": True}]
    return p


def job(**kw):
    from jobagent.dedup.normalize import title_key

    j = {"title": "Frontend Developer", "description": "React, JavaScript, TypeScript and automated testing. 1-2 years experience.",
         "skills_json": '{"required": ["React", "JavaScript", "TypeScript", "Automated testing"], "preferred": []}',
         "experience_min": 1, "experience_max": 2, "location_text": "Bengaluru, India", "work_mode": "hybrid",
         "employment_type": "full_time", "seniority": "junior"}
    j.update(kw)
    j["title_key"] = title_key(j["title"])
    return j


def test_explainable_match():
    prefs = {"locations": {"worldwide": False, "countries": ["IN"], "cities": []}, "work_modes": ["remote", "hybrid"],
             "employment_types": ["full_time"]}
    m = Scorer(profile(), prefs).score(job())
    assert 60 <= m["score"] <= 95
    assert set(m["matched_skills"]) >= {"React", "JavaScript", "TypeScript"}
    assert "Automated testing" in m["missing_skills"]
    assert "1–2 years" in m["experience"] and "approximately 1" in m["experience"]
    assert m["strengths"] and m["concerns"]
    assert {c["key"] for c in m["components"]} >= {"skills", "title", "experience", "location", "salary"}


def test_unknown_data_is_not_inflated():
    m = Scorer(profile(), {}).score(job(skills_json='{"required": [], "preferred": []}', description="", experience_min=None,
                                         experience_max=None, location_text=None, work_mode=None, employment_type=None, seniority=None))
    assert m["score"] < 75 and m["confidence"] < 0.5


def test_location_and_mode_mismatch_caps_score():
    prefs = {"locations": {"worldwide": False, "countries": ["DE"], "cities": []}, "work_modes": ["remote"]}
    m = Scorer(profile(), prefs).score(job())
    assert m["score"] <= 40 and m["cap_reason"]


def test_experience_gap_reduces_score():
    s1 = Scorer(profile(), {}).score(job())["score"]
    s2 = Scorer(profile(), {}).score(job(experience_min=5, experience_max=8, seniority="senior", title="Senior Frontend Developer"))["score"]
    assert s2 < s1 - 15


def test_filters_and_relevance():
    prefs = {"locations": {"worldwide": False, "countries": ["IN"], "cities": [], "remote_scope": "worldwide"}, "work_modes": [],
             "exclude_keywords": ["intern"], "experience": {"min": 0, "max": 2}}
    assert passes_filters(job(), prefs)[0]
    assert not passes_filters(job(title="Frontend Intern"), prefs)[0]
    assert not passes_filters(job(location_text="Berlin, Germany"), prefs)[0]
    assert passes_filters(job(location_text="Remote", work_mode="remote"), prefs)[0]
    assert not passes_filters(job(experience_min=6), prefs)[0]
    assert title_relevant("Senior Front-End Engineer (React)", ["Frontend Developer"])
    assert not title_relevant("Account Executive", ["Frontend Developer"])
    assert title_relevant("HR Generalist", ["HR Executive"])
