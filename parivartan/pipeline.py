"""End-to-end pipeline: parse -> scrape -> aggregate -> realign -> rewrite ->
score loop -> [intake interview on below-threshold runs] -> re-score -> export."""
from __future__ import annotations

import json
from pathlib import Path

from . import ats
from .aggregator import aggregate
from .export import export_change_report, export_docx
from .intake import (detect_gaps, evaluate_answer, generate_questions,
                     merge_bullet)
from .models import Change, ChangeReport, JobPosting, Resume
from .resume_parser import parse_resume
from .rewrite import (allowed_surfaced_terms, extract_facts, make_rewriter,
                      realign_location, validate_bullet)
from .scraper import load_offline_jds, scrape_similar_jds


def _ethics_gate(resume: Resume, pristine: Resume, facts: set[str],
                 changes: list[Change]) -> bool:
    """REVERT any rewrite containing invented facts. Numbers/metrics must come
    from the fact base; a target term is allowed only when the original text
    itself describes that activity. Returns True if anything was reverted."""
    reverted = False
    for ei, entry in enumerate(resume.experience):
        for bi, bullet in enumerate(entry.bullets):
            original = (pristine.experience[ei].bullets[bi]
                        if bi < len(pristine.experience[ei].bullets) else bullet)
            invented = validate_bullet(bullet, facts,
                                       allowed=allowed_surfaced_terms(original))
            if invented:
                entry.bullets[bi] = original
                changes.append(Change(
                    section=f"experience[{ei}].bullet[{bi}]", kind="bullet",
                    before=bullet, after=original, traceable_source=original,
                    reason=f"REVERTED by ethics gate — invented facts: {invented}"))
                reverted = True
    for pi, proj in enumerate(resume.projects):
        original = pristine.projects[pi] if pi < len(pristine.projects) else proj
        invented = validate_bullet(proj, facts,
                                   allowed=allowed_surfaced_terms(original))
        if invented:
            resume.projects[pi] = original
            changes.append(Change(
                section=f"projects[{pi}]", kind="bullet",
                before=proj, after=original, traceable_source=original,
                reason=f"REVERTED by ethics gate — invented facts: {invented}"))
            reverted = True
    invented_summary = validate_bullet(resume.summary, facts,
                                       allowed=allowed_surfaced_terms(pristine.summary))
    if invented_summary:
        changes.append(Change(section="summary", kind="summary",
                              before=resume.summary, after=pristine.summary,
                              traceable_source=pristine.summary,
                              reason=f"REVERTED by ethics gate — invented facts: {invented_summary}"))
        resume.summary = pristine.summary
        reverted = True
    return reverted


def run(resume_path: str | Path,
        seed_jd_path: str | Path,
        city: str,
        worked_example_path: str | Path,
        mode: str = "strict",
        offline_jds_dir: str | Path | None = None,
        posting_urls: list[str] | None = None,
        intake_answers: dict[str, str] | None = None,
        out_dir: str | Path = "output") -> ChangeReport:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    # Step 2 — parse the resume.
    resume = parse_resume(resume_path)
    pristine = parse_resume(resume_path)
    facts = extract_facts(resume.raw_text)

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

    # Steps 3+4+5 — realign, rewrite, score loop (first pass).
    rewriter = make_rewriter(worked_example_path, mode, role_title=profile.role_title)
    changes: list[Change] = []
    rewriter.realign_headline(resume, profile, dry_changes=changes)
    realign_location(resume, city, dry_changes=changes)
    resume, score1, breakdown, iterations, loop_changes = ats.iterate(
        resume, profile, rewriter)
    changes.extend(c for c in loop_changes if c not in changes)
    if _ethics_gate(resume, pristine, facts, changes):
        score1, breakdown = ats.score(resume, profile)
    initial_score = score1

    # Intake interview — only when below threshold. Questions are always
    # dumped for the user; provided answers are validated and merged.
    intake_records: list[dict] = []
    if score1 < ats.ATS_PASS_THRESHOLD:
        gaps = detect_gaps(resume, profile, breakdown)
        questions = generate_questions(gaps, resume)
        (out / "intake_questions.json").write_text(json.dumps(
            [{"id": q.id, "gap_skill": q.gap_skill, "question": q.text}
             for q in questions], indent=2), encoding="utf-8")

        if intake_answers:
            merged = 0
            for q in questions:
                if q.id not in intake_answers:
                    continue  # unanswered questions stay open for the user
                rec = evaluate_answer(q, intake_answers[q.id])
                intake_records.append(rec)
                if merge_bullet(resume, rec):
                    merged += 1
                    changes.append(Change(
                        section=rec["target_section"] or "projects", kind="intake",
                        before="", after=rec["new_bullet_draft"],
                        traceable_source=rec["user_answer"],
                        reason=f"Added from intake answer to {rec['id']} "
                               f"({rec['gap_skill']}, confidence {rec['confidence']}) — review/edit before use",
                        needs_review=True))
            if merged:
                # User-confirmed answers join the fact base, then re-run.
                facts |= extract_facts(" ".join(
                    intake_answers[q.id] for q in questions if q.id in intake_answers))
                resume, final_score, breakdown, it2, changes2 = ats.iterate(
                    resume, profile, rewriter)
                iterations += it2
                changes.extend(c for c in changes2 if c not in changes)
                if _ethics_gate(resume, pristine, facts, changes):
                    final_score, breakdown = ats.score(resume, profile)
            else:
                final_score, breakdown = ats.score(resume, profile)
        else:
            final_score = score1
    else:
        final_score = score1

    report = ChangeReport(
        ats_score=final_score, iterations=iterations, mode=mode, changes=changes,
        keywords_matched=breakdown["skills_matched"] + breakdown["tools_matched"],
        keywords_missing=breakdown["skills_missing"] + breakdown["tools_missing"],
        jds_used=profile.postings,
        score_breakdown={k: v for k, v in breakdown.items() if isinstance(v, float)},
        initial_ats_score=initial_score if intake_records or final_score != initial_score else None,
        intake_records=intake_records)

    export_docx(resume, out / "tailored_resume.docx")
    export_change_report(report, out / "change_report.md")
    return report
