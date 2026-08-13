"""Core data structures for Parivartan AI."""
from __future__ import annotations

import re
from dataclasses import dataclass, field


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


@dataclass
class JobPosting:
    title: str
    company: str
    location: str
    url: str
    description: str
    source: str = ""

    @property
    def dedupe_key(self) -> tuple[str, str]:
        return (_norm(self.title), _norm(self.company))


@dataclass
class TargetProfile:
    """Aggregated view of the target role built from the seed JD + scraped JDs."""
    role_title: str
    seniority: str                       # e.g. "senior (5+ years)"
    skills: list[str]                    # hard skills, frequency-ranked
    tools: list[str]                     # technologies/platforms, frequency-ranked
    responsibilities: list[str]          # canonical responsibility phrases
    keywords: dict[str, int]             # term -> frequency across all JDs
    postings: list[JobPosting] = field(default_factory=list)

    @property
    def all_terms(self) -> list[str]:
        return self.skills + self.tools


@dataclass
class ExperienceEntry:
    title: str
    company: str
    dates: str
    bullets: list[str] = field(default_factory=list)


@dataclass
class Resume:
    contact: str = ""
    headline: str = ""
    summary: str = ""
    skills: list[str] = field(default_factory=list)
    experience: list[ExperienceEntry] = field(default_factory=list)
    projects: list[str] = field(default_factory=list)
    education: list[str] = field(default_factory=list)
    certifications: list[str] = field(default_factory=list)
    raw_text: str = ""

    def full_text(self) -> str:
        """All ATS-visible text: headline, summary, skills, experience, projects, education, certifications."""
        parts = [self.headline, self.summary, " ".join(self.skills)]
        for e in self.experience:
            parts.append(f"{e.title} {e.company} " + " ".join(e.bullets))
        parts.extend(self.projects)
        parts.extend(self.education)
        parts.extend(self.certifications)
        return " ".join(p for p in parts if p)


@dataclass
class Change:
    section: str          # "headline" | "summary" | "skills" | "experience[0].bullet[2]" ...
    kind: str             # "title" | "bullet" | "summary" | "skills"
    before: str
    after: str
    reason: str
    traceable_source: str = ""   # the original fact the rewrite is grounded in
    needs_review: bool = False   # True for every title change / aggressive-mode edit


@dataclass
class ChangeReport:
    ats_score: float
    iterations: int
    mode: str                    # "strict" | "aggressive"
    changes: list[Change] = field(default_factory=list)
    keywords_matched: list[str] = field(default_factory=list)
    keywords_missing: list[str] = field(default_factory=list)
    jds_used: list[JobPosting] = field(default_factory=list)
    score_breakdown: dict[str, float] = field(default_factory=dict)
    initial_ats_score: float | None = None   # set when intake changed the score
    intake_records: list[dict] = field(default_factory=list)
