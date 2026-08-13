"""End-to-end pipeline: parse -> scrape -> aggregate -> realign -> rewrite -> score loop -> export."""
from __future__ import annotations

from pathlib import Path

from . import ats
from .aggregator import aggregate
from .export import export_change_report, export_docx
from .models import Change, ChangeReport, JobPosting
from .resume_parser import parse_resume
from .rewrite import (allowed_surfaced_terms, extract_facts, make_rewriter,
                      realign_location, validate_bullet)
from .scraper import load_offline_jds, scrape_similar_jds


def run(resume_path: str | Path,
        seed_jd_path: str | Path,
        city: str,
        worked_example_path: str | Path,
        mode: str = "strict",
        offline_jds_dir: str | Path | None = None,
        posting_urls: list[str] | None = None,
        out_dir: str | Path = "output") -> ChangeReport:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    # Step 2 — parse the resume.
    resume = parse_resume(resume_path)
    original_facts = extract_facts(resume.raw_text)

    # Step 1 — multi-JD scraping (or offline fixtures).
    seed_text = Path(seed_jd_path).read_text(encoding="utf-8")
    seed_lines = seed_text.splitlines()
    seed = JobPosting(
        title=seed_lines[0].split("|")[0].strip() if seed_lines else "Target Role",
        company="(seed JD)", location=city, url="seed://local",
        description=seed_text, source="seed")
    postings = (load_offline_jds(offline_jds_dir) if offline_jds_dir
                else scrape_similar_jds(seed.title, city, posting_urls))
    profile = aggregate(seed, postings)

    # Steps 3+4+5 — realign, rewrite, score loop.
    rewriter = make_rewriter(worked_example_path, mode, role_title=profile.role_title)
    changes: list = []
    rewriter.realign_headline(resume, profile, dry_changes=changes)
    realign_location(resume, city, dry_changes=changes)
    resume, final_score, breakdown, iterations, loop_changes = ats.iterate(
        resume, profile, rewriter)
    changes.extend(c for c in loop_changes if c not in changes)

    # Ethics gate — REVERT any rewrite containing invented facts, then re-score.
    # Numbers/metrics must always come from the original resume; a target term
    # is allowed only when the original bullet itself describes that activity.
    pristine = parse_resume(resume_path)
    reverted = 0
    for ei, entry in enumerate(resume.experience):
        for bi, bullet in enumerate(entry.bullets):
            original = pristine.experience[ei].bullets[bi]
            invented = validate_bullet(bullet, original_facts,
                                       allowed=allowed_surfaced_terms(original))
            if invented:
                entry.bullets[bi] = original
                changes.append(Change(
                    section=f"experience[{ei}].bullet[{bi}]", kind="bullet",
                    before=bullet, after=original, traceable_source=original,
                    reason=f"REVERTED by ethics gate — invented facts: {invented}"))
                reverted += 1
    for pi, proj in enumerate(resume.projects):
        original = pristine.projects[pi]
        invented = validate_bullet(proj, original_facts,
                                   allowed=allowed_surfaced_terms(original))
        if invented:
            resume.projects[pi] = original
            changes.append(Change(
                section=f"projects[{pi}]", kind="bullet",
                before=proj, after=original, traceable_source=original,
                reason=f"REVERTED by ethics gate — invented facts: {invented}"))
            reverted += 1
    invented_summary = validate_bullet(resume.summary, original_facts,
                                       allowed=allowed_surfaced_terms(pristine.summary))
    if invented_summary:
        changes.append(Change(section="summary", kind="summary",
                              before=resume.summary, after=pristine.summary,
                              traceable_source=pristine.summary,
                              reason=f"REVERTED by ethics gate — invented facts: {invented_summary}"))
        resume.summary = pristine.summary
        reverted += 1
    if reverted:
        final_score, breakdown = ats.score(resume, profile)

    report = ChangeReport(
        ats_score=final_score, iterations=iterations, mode=mode, changes=changes,
        keywords_matched=breakdown["skills_matched"] + breakdown["tools_matched"],
        keywords_missing=breakdown["skills_missing"] + breakdown["tools_missing"],
        jds_used=profile.postings,
        score_breakdown={k: v for k, v in breakdown.items() if isinstance(v, float)})

    export_docx(resume, out / "tailored_resume.docx")
    export_change_report(report, out / "change_report.md")
    return report
