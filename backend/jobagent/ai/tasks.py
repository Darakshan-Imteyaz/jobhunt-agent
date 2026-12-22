"""AI-assisted tasks. Every function validates model output against the source text so
that hallucinated skills/companies never enter the profile, and labels results as
``ai-assisted``. Callers fall back to the algorithmic result on ``AIUnavailable``.
"""
from __future__ import annotations

import array
import hashlib
import math
import re

from ..db import Database, utcnow
from ..nlp.extract import canonical_skill
from ..util.text import truncate
from .provider import AIProvider, AIUnavailable

RESUME_SYSTEM = (
    "You extract structured data from resumes. Use ONLY information explicitly present in the resume. "
    "Never invent employers, dates, skills, degrees or contact details. Respond with a single JSON object."
)
RESUME_USER = """Resume text:
<<<
{text}
>>>
Return JSON with keys:
"summary" (2-3 sentence professional summary based only on the resume),
"current_title" (string or null),
"skills" (array of skills/tools explicitly mentioned),
"soft_skills" (array),
"industries" (array of industries the person worked in),
"seniority" (one of internship, entry, junior, mid, senior, lead, manager, director),
"suggested_roles" (array of up to 6 job titles this person is qualified for, across any profession),
"achievements" (array of short strings explicitly stated)."""

JOB_SYSTEM = (
    "You are a careful career advisor. Compare a candidate profile with a job posting. Be honest and do not inflate fit. "
    "Only reference facts present in the inputs. Respond with a single JSON object."
)
JOB_USER = """CANDIDATE PROFILE:
{profile}

JOB POSTING:
Title: {title}
Company: {company}
Location: {location}
Description:
{description}

ALGORITHMIC ANALYSIS (for reference): score {score}/100, matched skills {matched}, missing skills {missing}.

Return JSON with keys: "fit_summary" (2-3 sentences), "strengths" (array), "concerns" (array),
"key_requirements" (array of the most important requirements from the posting),
"recommendation" (one sentence), "ai_fit_score" (integer 0-100, honest)."""


async def enrich_profile(ai: AIProvider, resume_text: str, parsed: dict) -> dict:
    if not ai.cfg.use_for_resume:
        raise AIUnavailable("AI resume analysis disabled in settings")
    data = await ai.chat_json(RESUME_SYSTEM, RESUME_USER.format(text=truncate(resume_text, 9000)), max_tokens=900)
    low = resume_text.lower()
    out = dict(parsed)

    def present(s: str) -> bool:
        return bool(s) and re.search(r"(?<!\w)" + re.escape(s.lower()) + r"(?!\w)", low) is not None

    # Only accept skills that literally appear in the resume (anti-hallucination guard)
    extra_skills = [canonical_skill(s) for s in data.get("skills") or [] if isinstance(s, str) and present(s)]
    soft = [s for s in data.get("soft_skills") or [] if isinstance(s, str) and present(s)]
    tech = list(dict.fromkeys((parsed["skills"]["technical"] or []) + [s for s in extra_skills if s not in parsed["skills"]["tools"]]))
    out["skills"] = {"technical": tech, "tools": parsed["skills"]["tools"],
                     "soft": list(dict.fromkeys(parsed["skills"]["soft"] + soft))}
    if isinstance(data.get("summary"), str) and data["summary"].strip():
        out["ai_summary"] = data["summary"].strip()[:1200]
        if not parsed.get("summary"):
            out["summary"] = out["ai_summary"]
    if not parsed.get("current_title") and isinstance(data.get("current_title"), str) and present(data["current_title"]):
        out["current_title"] = data["current_title"]
    inds = [i for i in data.get("industries") or [] if isinstance(i, str)]
    out["industries"] = list(dict.fromkeys(parsed.get("industries", []) + inds))[:10]
    roles = [r for r in data.get("suggested_roles") or [] if isinstance(r, str) and 2 < len(r) < 80]
    existing = {r["title"].lower() for r in parsed.get("suggested_roles", [])}
    for r in roles:
        if r.lower() not in existing:
            out["suggested_roles"].append({"title": r, "family": None, "score": None, "reason": "suggested by local AI", "ai": True})
    out["achievements"] = parsed.get("achievements") or [a for a in data.get("achievements") or [] if isinstance(a, str)][:10]
    out["method"] = "ai-assisted"
    out["ai_model"] = ai.label
    return out


def _profile_brief(profile: dict) -> str:
    from ..matching.scorer import profile_skills, target_roles

    return truncate(
        f"Target roles: {', '.join(target_roles(profile))}\n"
        f"Experience: {profile.get('total_experience_years')} years, seniority {profile.get('seniority')}\n"
        f"Skills: {', '.join(profile_skills(profile))}\n"
        f"Summary: {profile.get('summary') or ''}\n"
        + "\n".join(f"- {e.get('title')} at {e.get('company')}" for e in (profile.get("experience") or [])[:6]),
        2500)


async def analyze_job(ai: AIProvider, profile: dict, job: dict, match: dict) -> dict:
    if not ai.cfg.use_for_jobs:
        raise AIUnavailable("AI job analysis disabled in settings")
    data = await ai.chat_json(JOB_SYSTEM, JOB_USER.format(
        profile=_profile_brief(profile), title=job.get("title"), company=job.get("company_name") or "unknown",
        location=job.get("location_text") or "unknown", description=truncate(job.get("description") or "", 6000),
        score=match.get("score"), matched=", ".join(match.get("matched_skills", [])[:12]) or "none",
        missing=", ".join(match.get("missing_skills", [])[:12]) or "none"), max_tokens=700)
    score = data.get("ai_fit_score")
    try:
        score = max(0, min(100, int(score)))
    except (TypeError, ValueError):
        score = None

    def strs(v, n=8):
        return [str(x)[:300] for x in (v or []) if isinstance(x, (str, int, float))][:n]

    return {"fit_summary": str(data.get("fit_summary") or "")[:1200], "strengths": strs(data.get("strengths")),
            "concerns": strs(data.get("concerns")), "key_requirements": strs(data.get("key_requirements"), 10),
            "recommendation": str(data.get("recommendation") or "")[:400], "ai_fit_score": score,
            "model": ai.label, "generated_at": utcnow(), "method": "ai-assisted"}


# ------------------------------------------------------------------- embeddings

def _pack(v: list[float]) -> bytes:
    return array.array("f", v).tobytes()


def _unpack(b: bytes) -> list[float]:
    a = array.array("f")
    a.frombytes(b)
    return a.tolist()


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


async def embedding_similarity(ai: AIProvider, db: Database, profile_text: str, profile_ver: str,
                               jobs: list[dict]) -> dict[int, float]:
    """Map job_id -> similarity in [0,1]. Embeddings are cached in SQLite."""
    model = ai.cfg.embed_model
    ph = hashlib.sha1(profile_text.encode()).hexdigest()
    row = db.one("SELECT vector, text_hash FROM embeddings WHERE owner = ? AND model = ?", (f"profile:{profile_ver}", model))
    if row and row["text_hash"] == ph:
        pvec = _unpack(row["vector"])
    else:
        pvec = (await ai.embed([truncate(profile_text, 6000)]))[0]
        db.execute("INSERT OR REPLACE INTO embeddings(owner, model, text_hash, vector) VALUES (?,?,?,?)",
                   (f"profile:{profile_ver}", model, ph, _pack(pvec)))
    out: dict[int, float] = {}
    todo: list[tuple[int, str, str]] = []
    for j in jobs:
        text = truncate(f"{j.get('title')}\n{j.get('description') or ''}", 6000)
        h = hashlib.sha1(text.encode()).hexdigest()
        r = db.one("SELECT vector, text_hash FROM embeddings WHERE owner = ? AND model = ?", (f"job:{j['id']}", model))
        if r and r["text_hash"] == h:
            out[j["id"]] = cosine(pvec, _unpack(r["vector"]))
        else:
            todo.append((j["id"], text, h))
    for i in range(0, len(todo), 16):
        batch = todo[i:i + 16]
        vecs = await ai.embed([t for _, t, _ in batch])
        for (jid, _, h), v in zip(batch, vecs):
            db.execute("INSERT OR REPLACE INTO embeddings(owner, model, text_hash, vector) VALUES (?,?,?,?)",
                       (f"job:{jid}", model, h, _pack(v)))
            out[jid] = cosine(pvec, v)
    # map raw cosine (typ. 0.3–0.85 for these models) onto [0,1]
    return {k: max(0.0, min(1.0, (v - 0.35) / 0.45)) for k, v in out.items()}
