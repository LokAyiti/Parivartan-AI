"""ATS scoring and the rewrite-until-90% iteration loop.

Scoring formula (0-100, weighted composite):

    score = 100 * (0.40 * hard_skill_coverage
                 + 0.25 * tool_coverage
                 + 0.15 * responsibility_coverage
                 + 0.10 * tfidf_cosine(resume_text, jd_text)
                 + 0.10 * title_alignment)

- coverage(X) = |target terms of type X found in resume| / |target terms of type X|
- term matching is stem-tolerant (shared with aggregator._stem_match)
- tfidf_cosine uses stdlib-only TF-IDF over the resume vs the aggregated JD blob
- title_alignment = 1.0 if the resume headline contains the target role title
  (or a clear synonym), else 0.0

Gate: PASS at >= ATS_PASS_THRESHOLD (90%). Below the gate, the weakest
component is identified and its sections are re-rewritten, up to MAX_ITERS.
"""
from __future__ import annotations

import math
import re
from collections import Counter

from .aggregator import STOPWORDS, _stem_match
from .models import Resume, TargetProfile

ATS_PASS_THRESHOLD = 90.0
MAX_ITERS = 3

WEIGHTS = {"skills": 0.40, "tools": 0.25, "responsibilities": 0.15,
           "tfidf": 0.10, "title": 0.10}

_TITLE_SYNONYMS = {
    "data engineer": ["data engineer", "etl developer", "data platform engineer",
                      "analytics engineer", "big data engineer"],
}


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z][a-z0-9/+.-]{2,}", text.lower())
            if t not in STOPWORDS]


def _tfidf_cosine(a: str, b: str) -> float:
    """Two-document TF-IDF cosine with smoothed IDF (shared terms keep weight > 0)."""
    ta, tb = Counter(_tokens(a)), Counter(_tokens(b))
    vocab = set(ta) | set(tb)
    if not vocab:
        return 0.0
    n_docs = 2

    def vec(tf: Counter) -> dict[str, float]:
        out = {}
        for t in vocab:
            if tf[t]:
                df = (t in ta) + (t in tb)
                idf = math.log((n_docs + 1) / (df + 0.5)) + 1.0
                out[t] = (1 + math.log(tf[t])) * idf
        return out

    va, vb = vec(ta), vec(tb)
    num = sum(va.get(t, 0) * vb.get(t, 0) for t in vocab)
    den = math.sqrt(sum(v * v for v in va.values())) * math.sqrt(sum(v * v for v in vb.values()))
    return num / den if den else 0.0


def _coverage(resume_text: str, terms: list[str]) -> tuple[float, list[str], list[str]]:
    if not terms:
        return 1.0, [], []
    matched = [t for t in terms if _stem_match(resume_text, t)]
    missing = [t for t in terms if t not in matched]
    return len(matched) / len(terms), matched, missing


def _title_alignment(resume: Resume, profile: TargetProfile) -> float:
    headline = resume.headline.lower()
    key = profile.role_title.strip().lower()
    candidates = _TITLE_SYNONYMS.get(key, [key])
    return 1.0 if any(c in headline for c in candidates) else 0.0


def score(resume: Resume, profile: TargetProfile) -> tuple[float, dict]:
    """Return (score_0_100, breakdown) for a resume against the target profile."""
    text = resume.full_text().lower()
    jd_blob = " \n".join(p.description for p in profile.postings).lower()

    s_cov, s_matched, s_missing = _coverage(text, profile.skills)
    t_cov, t_matched, t_missing = _coverage(text, profile.tools)
    r_cov, _, r_missing = _coverage(
        text, [r.lower() for r in profile.responsibilities[:8]]) \
        if profile.responsibilities else (1.0, [], [])
    # responsibility coverage via shared content words instead of full-phrase match
    if profile.responsibilities:
        resp_terms = {w for r in profile.responsibilities for w in _tokens(r)}
        hit = sum(1 for w in resp_terms if w in _tokens(text))
        r_cov = hit / len(resp_terms) if resp_terms else 1.0

    breakdown = {
        "skills": s_cov, "tools": t_cov, "responsibilities": r_cov,
        "tfidf": _tfidf_cosine(resume.full_text(), jd_blob),
        "title": _title_alignment(resume, profile),
        "skills_matched": s_matched, "skills_missing": s_missing,
        "tools_matched": t_matched, "tools_missing": t_missing,
    }
    total = sum(WEIGHTS[k] * breakdown[k] for k in WEIGHTS)
    return round(100 * total, 1), breakdown


def weakest_component(breakdown: dict) -> str:
    """Weighted contribution lost, per component — where re-rewriting pays most."""
    losses = {k: WEIGHTS[k] * (1.0 - breakdown[k]) for k in WEIGHTS}
    return max(losses, key=losses.get)


def iterate(resume: Resume, profile: TargetProfile, rewriter,
            threshold: float = ATS_PASS_THRESHOLD, max_iters: int = MAX_ITERS):
    """Score -> rewrite weakest sections -> re-score, until >= threshold.

    `rewriter` must expose: rewrite_bullet(bullet, profile, missing_terms) -> str
    and rewrite_summary(summary, profile) -> str.
    Returns (resume, score, breakdown, iterations, all_changes).
    """
    changes = []
    for it in range(1, max_iters + 1):
        current, breakdown = score(resume, profile)
        if current >= threshold:
            return resume, current, breakdown, it - 1, changes
        weak = weakest_component(breakdown)
        missing = breakdown["skills_missing"] + breakdown["tools_missing"]

        if weak in ("skills", "tools", "responsibilities", "tfidf"):
            for entry in resume.experience:
                entry.bullets = [
                    rewriter.rewrite_bullet(b, profile, missing, dry_changes=changes)
                    for b in entry.bullets]
            resume.projects = [
                rewriter.rewrite_bullet(p, profile, missing, dry_changes=changes)
                for p in resume.projects]
            resume.summary = rewriter.rewrite_summary(resume.summary, profile,
                                                      dry_changes=changes)
        elif weak == "title":
            rewriter.realign_headline(resume, profile, dry_changes=changes)
    final, breakdown = score(resume, profile)
    return resume, final, breakdown, max_iters, changes
