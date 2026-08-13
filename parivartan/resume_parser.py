"""Parse PDF / DOCX / TXT resumes into a structured Resume.

Section detection is heading-keyword based; bullets are lines starting with
-, *, •, or –. Experience entries are header lines containing a date range.
Kept deliberately simple: complex resumes should be normalized upstream.
"""
from __future__ import annotations

import re
from pathlib import Path

from .models import ExperienceEntry, Resume

_HEADINGS = {
    "summary": ("summary", "profile", "objective", "about", "professional summary"),
    "skills": ("skills", "technical skills", "technologies", "competencies"),
    "experience": ("experience", "work experience", "employment", "work history",
                   "professional experience"),
    "projects": ("projects", "personal projects", "selected projects"),
    "education": ("education", "academic"),
    "certifications": ("certifications", "certificates", "licenses"),
}
_BULLET_RE = re.compile(r"^\s*[-*•–]\s+")
_DATE_RE = re.compile(
    r"((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*\d{4}|\d{4})"
    r"\s*[-–—to]+\s*"
    r"((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*\d{4}|\d{4}|present|current)",
    re.I)


def _read_text(path: str | Path) -> str:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader
        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    if suffix == ".docx":
        import docx
        return "\n".join(p.text for p in docx.Document(str(path)).paragraphs)
    return path.read_text(encoding="utf-8", errors="replace")


def _classify_heading(line: str) -> str | None:
    key = line.strip().lower().strip(":")
    for section, names in _HEADINGS.items():
        if key in names:
            return section
    return None


_CONTACT_RE = re.compile(
    r"@|\bphone\b|\blocation\b|\blinkedin\b|\bgithub\b|\+?\d[\d ()-]{6,}\d", re.I)

_SKILL_LABEL_WORDS = {
    "programming", "protocols", "microcontrollers", "tools", "rtos",
    "standards", "traceability", "languages", "frameworks", "platforms",
    "technical skills", "skills",
}


def _looks_like_contact(line: str) -> bool:
    return bool(_CONTACT_RE.search(line))


def parse_resume(path: str | Path) -> Resume:
    text = _read_text(path)
    lines = [ln.rstrip() for ln in text.splitlines()]
    resume = Resume(raw_text=text)

    # First non-empty line = name/contact block; following contact lines
    # (location/email/phone) join the contact block; a remaining line may be a headline.
    nonempty = [ln.strip() for ln in lines if ln.strip()]
    idx = 0
    while idx < len(nonempty) and (idx == 0 or _looks_like_contact(nonempty[idx])):
        resume.contact = (resume.contact + " | " + nonempty[idx]).strip(" |")
        idx += 1
    if idx < len(nonempty) and not _classify_heading(nonempty[idx]):
        resume.headline = nonempty[idx]

    section: str | None = None
    current: ExperienceEntry | None = None
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        heading = _classify_heading(stripped)
        if heading:
            section = heading
            current = None
            continue
        if section is None:
            continue

        if section == "experience":
            m = _DATE_RE.search(stripped)
            if m and not _BULLET_RE.match(stripped):
                header = _DATE_RE.sub("", stripped)
                parts = [p.strip(" -|,") for p in re.split(r"\s*[|,]\s*", header) if p.strip(" -|,")]
                current = ExperienceEntry(
                    title=parts[0] if parts else header.strip(),
                    company=parts[1] if len(parts) > 1 else "",
                    dates=m.group(0).strip())
                resume.experience.append(current)
            elif _BULLET_RE.match(stripped) and current is not None:
                current.bullets.append(_BULLET_RE.sub("", stripped))
            elif current is not None and current.bullets:
                # Wrapped bullet continuation (PDF line wraps lose the marker).
                current.bullets[-1] += " " + stripped
        elif section == "skills":
            line_txt = _BULLET_RE.sub("", stripped)
            # "CI/CD & Version Control: Git, Jenkins" -> keep skill terms from
            # BOTH sides of the label colon; drop only structural label words.
            label, sep, rest = line_txt.partition(":")
            if sep and len(label) < 45:
                line_txt = label.replace("&", ",") + "," + rest
            for tok in re.split(r"[,;•|]", line_txt):
                tok = tok.strip()
                if tok and tok.lower() not in _SKILL_LABEL_WORDS:
                    resume.skills.append(tok)
        elif section == "summary":
            resume.summary = (resume.summary + " " + stripped).strip()
        elif section == "projects":
            resume.projects.append(_BULLET_RE.sub("", stripped))
        elif section == "education":
            resume.education.append(_BULLET_RE.sub("", stripped))
        elif section == "certifications":
            resume.certifications.append(_BULLET_RE.sub("", stripped))

    return resume
