"""Export the tailored resume (ATS-friendly DOCX) and the change report."""
from __future__ import annotations

from pathlib import Path

from .models import ChangeReport, Resume


def export_docx(resume: Resume, path: str | Path) -> Path:
    """Single-column, no tables/graphics/text-boxes — ATS-parseable DOCX."""
    import docx

    doc = docx.Document()
    doc.add_heading(resume.contact, level=0)
    if resume.headline:
        doc.add_paragraph(resume.headline).runs[0].bold = True
    if resume.summary:
        doc.add_heading("Summary", level=1)
        doc.add_paragraph(resume.summary)
    if resume.skills:
        doc.add_heading("Skills", level=1)
        doc.add_paragraph(", ".join(resume.skills))
    if resume.experience:
        doc.add_heading("Experience", level=1)
        for e in resume.experience:
            p = doc.add_paragraph()
            p.add_run(f"{e.title} — {e.company}").bold = True
            doc.add_paragraph(e.dates)
            for b in e.bullets:
                doc.add_paragraph(b, style="List Bullet")
    if resume.projects:
        doc.add_heading("Projects", level=1)
        for p in resume.projects:
            doc.add_paragraph(p, style="List Bullet")
    if resume.education:
        doc.add_heading("Education", level=1)
        for e in resume.education:
            doc.add_paragraph(e)
    if resume.certifications:
        doc.add_heading("Certifications", level=1)
        for c in resume.certifications:
            doc.add_paragraph(c)
    path = Path(path)
    doc.save(str(path))
    return path


def export_change_report(report: ChangeReport, path: str | Path) -> Path:
    lines = [
        "# Parivartan AI — Change Report",
        "",
        f"- Final ATS score: **{report.ats_score}%** (iterations: {report.iterations})",
        f"- Mode: **{report.mode}**",
    ]
    if report.initial_ats_score is not None:
        lines.append(f"- Initial ATS score (pre-intake): **{report.initial_ats_score}%**")
    lines += [
        "",
        "## Job descriptions used",
    ]
    for jd in report.jds_used:
        lines.append(f"- {jd.title} @ {jd.company} ({jd.location or 'n/a'}) — {jd.url}")
    if report.intake_records:
        lines += ["", "## Intake interview"]
        for rec in report.intake_records:
            lines += [
                f"### Gap: {rec['gap_skill']} — {rec['status']} (confidence: {rec['confidence']})",
                f"- Q ({rec['id']}): {rec['question_asked']}",
                f"- A: {rec['user_answer']}",
            ]
            if rec["new_bullet_draft"]:
                lines.append(f"- Draft bullet: {rec['new_bullet_draft']}")
            lines.append("")
    lines += [
        "",
        "## Score breakdown",
    ]
    for k, v in report.score_breakdown.items():
        if isinstance(v, float):
            lines.append(f"- {k}: {v:.2f}")
    lines += [
        "",
        f"## Keywords matched ({len(report.keywords_matched)})",
        ", ".join(report.keywords_matched) or "(none)",
        "",
        f"## Keywords still missing ({len(report.keywords_missing)})",
        ", ".join(report.keywords_missing) or "(none)",
        "",
        "## Changes",
    ]
    for i, c in enumerate(report.changes, 1):
        flag = " ⚠️ **NEEDS REVIEW**" if c.needs_review else ""
        lines += [
            f"### {i}. [{c.kind}] {c.section}{flag}",
            f"- Reason: {c.reason}",
            f"- Before: {c.before}",
            f"- After: {c.after}",
        ]
        if c.traceable_source and c.traceable_source != c.before:
            lines.append(f"- Traceable to original fact: {c.traceable_source}")
        lines.append("")
    path = Path(path)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
