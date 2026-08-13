"""Parivartan AI — FastAPI backend.

Wraps the parivartan pipeline as HTTP services. Designed for deployment as a
long-running Docker container (Railway / Render / Fly.io) — NOT a serverless
function, because JD scraping uses headless browsers (Scrapling) and can
exceed serverless timeouts.

Security: user LLM keys arrive per-request in X-LLM-* headers and are never
logged, stored, or persisted (see app/llm_factory.py).
"""
from __future__ import annotations

import asyncio
import copy
import os
import sys
import tempfile
import uuid
from dataclasses import asdict
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

# Local dev: repo root holds the parivartan package; Docker copies it beside app/.
_REPO_ROOT = Path(__file__).resolve().parents[2]
for _p in (_REPO_ROOT, Path(__file__).resolve().parents[1]):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from parivartan import ats  # noqa: E402
from parivartan.aggregator import aggregate  # noqa: E402
from parivartan.export import export_docx  # noqa: E402
from parivartan.models import (Change, ExperienceEntry, JobPosting, Resume,  # noqa: E402
                               TargetProfile)
from parivartan.pipeline import _ethics_gate  # noqa: E402
from parivartan.resume_parser import parse_resume  # noqa: E402
from parivartan.rewrite import (extract_facts, load_worked_examples,  # noqa: E402
                                realign_headline, realign_location)
from parivartan.scraper import MAX_POSTINGS, scrape_similar_jds  # noqa: E402

from app.llm_factory import make_rewriter_from_headers  # noqa: E402

WORKED_EXAMPLES = Path(os.environ.get(
    "WORKED_EXAMPLES", _REPO_ROOT / "examples" / "worked_examples.json"))

app = FastAPI(title="Parivartan AI API", version="0.2.0")

_origins = [o.strip() for o in os.environ.get(
    "FRONTEND_ORIGINS", "http://localhost:3000").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-LLM-Provider", "X-LLM-Model",
                   "X-LLM-API-Key", "X-LLM-Base-URL"],
)

# ------------------------------------------------------------------ helpers
def resume_from_dict(d: dict) -> Resume:
    exp = [ExperienceEntry(**e) for e in d.get("experience", [])]
    known = {"contact", "headline", "summary", "skills", "projects",
             "education", "certifications", "raw_text"}
    return Resume(experience=exp,
                  **{k: v for k, v in d.items() if k in known})


def profile_from_dict(d: dict) -> TargetProfile:
    postings = [JobPosting(**p) for p in d.get("postings", [])]
    known = {"role_title", "seniority", "skills", "tools",
             "responsibilities", "keywords"}
    return TargetProfile(postings=postings,
                         **{k: v for k, v in d.items() if k in known})


def _llm_headers(provider, model, api_key, base_url):
    """Pass-through for X-LLM-* headers. Never log or persist these values."""
    return provider, model, api_key, base_url


# ------------------------------------------------------------------ models
class ScrapeRequest(BaseModel):
    seed_jd: str
    city: str
    posting_urls: list[str] = []
    seed_title: str = "Data Engineer"


class RewriteRequest(BaseModel):
    resume: dict
    target_profile: dict
    mode: str = "strict"
    city: str = ""


class ScoreRequest(BaseModel):
    resume: dict
    target_profile: dict


class ExportRequest(BaseModel):
    resume: dict


# ------------------------------------------------------------------ endpoints
@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/parse-resume")
async def parse_resume_endpoint(file: UploadFile = File(...)):
    suffix = Path(file.filename or "resume.txt").suffix or ".txt"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(await file.read())
        tmp_path = tmp.name
    try:
        resume = parse_resume(tmp_path)
    finally:
        Path(tmp_path).unlink(missing_ok=True)
    return asdict(resume)


# ---- /scrape-jds: long-running -> job ID + polling ------------------------
_JOBS: dict[str, dict] = {}


def _run_scrape(job_id: str, req: ScrapeRequest):
    job = _JOBS[job_id]
    seed = JobPosting(title=req.seed_title, company="(seed JD)",
                      location=req.city, url="seed://api",
                      description=req.seed_jd, source="seed")
    try:
        postings = scrape_similar_jds(
            req.seed_title, req.city, req.posting_urls,
            progress_cb=lambda n: job.update(found=n))
        job.update(status="complete",
                   profile=asdict(aggregate(seed, postings)))
    except Exception as exc:  # anti-bot, browser missing, network
        # Degrade gracefully: a seed-only profile keeps the flow usable.
        profile = aggregate(seed, [])
        job.update(status="complete", warning=f"live scraping unavailable "
                   f"({exc}); aggregated from the seed JD only",
                   profile=asdict(profile))


@app.post("/scrape-jds")
async def scrape_jds(req: ScrapeRequest, background_tasks: BackgroundTasks):
    job_id = uuid.uuid4().hex[:12]
    _JOBS[job_id] = {"status": "running", "found": 0, "target": MAX_POSTINGS,
                     "profile": None, "error": None}
    background_tasks.add_task(asyncio.to_thread, _run_scrape, job_id, req)
    return {"job_id": job_id, "status_url": f"/scrape-jds/{job_id}/status"}


@app.get("/scrape-jds/{job_id}/status")
def scrape_status(job_id: str):
    job = _JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "unknown job_id")
    return job


# ---- /rewrite --------------------------------------------------------------
@app.post("/rewrite")
def rewrite(req: RewriteRequest,
            x_llm_provider: str | None = Header(default=None),
            x_llm_model: str | None = Header(default=None),
            x_llm_api_key: str | None = Header(default=None),
            x_llm_base_url: str | None = Header(default=None)):
    provider, model, api_key, base_url = _llm_headers(
        x_llm_provider, x_llm_model, x_llm_api_key, x_llm_base_url)
    resume = resume_from_dict(req.resume)
    profile = profile_from_dict(req.target_profile)
    pristine = copy.deepcopy(resume)
    facts = extract_facts(resume.raw_text or resume.full_text())

    examples = load_worked_examples(WORKED_EXAMPLES)
    try:
        rewriter = make_rewriter_from_headers(
            provider, model, api_key, base_url, examples, req.mode,
            role_title=profile.role_title)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    changes: list[Change] = []
    rewriter.realign_headline(resume, profile, dry_changes=changes)
    if req.city:
        realign_location(resume, req.city, dry_changes=changes)
    resume, score, breakdown, iterations, loop_changes = ats.iterate(
        resume, profile, rewriter)
    changes.extend(c for c in loop_changes if c not in changes)
    if _ethics_gate(resume, pristine, facts, changes):
        score, breakdown = ats.score(resume, profile)

    return {
        "resume": asdict(resume),
        "change_report": {
            "ats_score": score,
            "iterations": iterations,
            "mode": req.mode,
            "changes": [asdict(c) for c in changes],
            "keywords_matched": breakdown["skills_matched"] + breakdown["tools_matched"],
            "keywords_missing": breakdown["skills_missing"] + breakdown["tools_missing"],
            "score_breakdown": {k: v for k, v in breakdown.items()
                                if isinstance(v, float)},
        },
    }


# ---- /score ----------------------------------------------------------------
@app.post("/score")
def score(req: ScoreRequest):
    resume = resume_from_dict(req.resume)
    profile = profile_from_dict(req.target_profile)
    total, breakdown = ats.score(resume, profile)
    return {"ats_score": total,
            "score_breakdown": {k: v for k, v in breakdown.items()
                                if isinstance(v, float)},
            "keywords_matched": breakdown["skills_matched"] + breakdown["tools_matched"],
            "keywords_missing": breakdown["skills_missing"] + breakdown["tools_missing"]}


# ---- /export ---------------------------------------------------------------
@app.post("/export")
def export(req: ExportRequest):
    resume = resume_from_dict(req.resume)
    tmp = Path(tempfile.mkdtemp()) / "tailored_resume.docx"
    export_docx(resume, tmp)
    return FileResponse(str(tmp), filename="tailored_resume.docx",
                        media_type="application/vnd.openxmlformats-"
                                   "officedocument.wordprocessingml.document")
