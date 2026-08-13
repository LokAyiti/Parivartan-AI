"""Intake Interview module — surfaces REAL, undocumented experience before
declaring a below-threshold rewrite "final".

Runs after the first ATS score loop when the gap is caused by missing
skills/tools rather than wording. For each gap it looks for a plausible but
under-documented connection already hinted at in the resume (coursework line,
generic bullet, automation described in non-data language), then generates a
short targeted question. Only facts the user explicitly confirms become new
bullets; thin or negative answers are logged as unaddressed gaps instead of
being forced into a false fit.

Schema per answered question (matches the module spec):
    {"id", "gap_skill", "question_asked", "user_answer",
     "new_bullet_draft", "confidence", "status",
     "target_section"}   # status: added / needs_more_detail / not_applicable
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .models import Resume, TargetProfile

MAX_QUESTIONS = 7

# gap term -> (hint patterns in the resume, question templates).
# {term} = gap skill, {role}/{company} = hinted experience entry,
# {hint} = the resume line that hinted at a connection.
_GAP_MAP: dict[str, dict] = {
    "aws": {"hints": [r"\bcloud computing\b", r"\bcloud\b"],
            "questions": [
                "Your education lists '{hint}' — did you complete any hands-on "
                "project, lab, or assignment using {term} (or another cloud)? "
                "What did you build, and with which services?"]},
    "azure": {"hints": [r"\bcloud computing\b", r"\bcloud\b"],
              "questions": [
                  "Your education lists '{hint}' — did you complete any hands-on "
                  "project, lab, or assignment using {term} (or another cloud)? "
                  "What did you build, and with which services?"]},
    "gcp": {"hints": [r"\bcloud computing\b", r"\bcloud\b"],
            "questions": [
                "Your education lists '{hint}' — did you complete any hands-on "
                "project, lab, or assignment using {term} (or another cloud)? "
                "What did you build, and with which services?"]},
    "airflow": {"hints": [r"\bjenkins\b", r"\bci/cd\b", r"\borchestrat", r"\bschedul"],
                "questions": [
                    "At {company} you mention CI pipelines/automation — was any "
                    "workflow scheduled or orchestrated (cron, Jenkins, {term}, "
                    "similar)? What did it run, how often, and what triggered it?"]},
    "kafka": {"hints": [r"\bstream", r"\btelemetry\b", r"\bsensor data\b"],
              "questions": [
                  "Your work at {company} involves streaming/telemetry data — how "
                  "did that data actually move (message queue, {term}, serial "
                  "feed, files)? What volume per day, and who consumed it?"]},
    "spark": {"hints": [r"\bpyspark\b", r"\betl\b", r"\bdata streams\b"],
              "questions": [
                  "You mention ETL/data processing work — did any of it use "
                  "{term} or another distributed compute framework? What was "
                  "the data size and what did the job produce?"]},
    "databricks": {"hints": [r"\bpyspark\b", r"\bspark\b", r"\bcloud computing\b"],
                   "questions": [
                       "Have you used {term} (or a similar notebook/Spark "
                       "platform) in any real project, coursework, or job? What "
                       "did you build and on what data?"]},
    "delta lake": {"hints": [r"\bdatabase\b", r"\bdbms\b", r"\bsql\b"],
                   "questions": [
                       "Your background mentions databases/SQL — have you worked "
                       "with any lakehouse/table format ({term}, Delta, Iceberg) "
                       "or a data warehouse in practice? What did you build?"]},
    "data warehousing": {"hints": [r"\bdatabase\b", r"\bdbms\b", r"\bsql\b"],
                         "questions": [
                             "You list database coursework/SQL work — did you ever "
                             "design a schema, star/dimensional model, or reporting "
                             "warehouse ({term}) for real data? What was it for?"]},
}
_GENERIC_QUESTION = (
    "Have you built any personal projects, notebooks, dashboards, or side "
    "scripts involving {term}? What was the scale and stack?")

_NEGATIVE_RE = re.compile(
    r"\b(never|not really|nope|no\b|haven't|have not|only read|just read|"
    r"theoretical|studied about|read about|no hands|didn't use|did not use)\b", re.I)
_VAGUE_RE = re.compile(r"\b(some|stuff|things|various|etc)\b", re.I)
_NUMBER_RE = re.compile(r"\d")


@dataclass
class GapArea:
    term: str
    kind: str                     # "skill" | "tool"
    hints: list[str] = field(default_factory=list)   # resume lines hinting a connection
    entry_index: int | None = None                   # experience entry the hint lives in


@dataclass
class Question:
    id: str
    gap_skill: str
    text: str
    entry_index: int | None


def _hint_lines(resume: Resume, patterns: list[str]) -> tuple[list[str], int | None]:
    """Find resume lines matching any hint pattern; return (lines, entry_index)."""
    hits: list[str] = []
    entry_idx: int | None = None
    for ei, entry in enumerate(resume.experience):
        for b in entry.bullets:
            if any(re.search(p, b, re.I) for p in patterns):
                hits.append(f"{entry.title} @ {entry.company}: {b[:110]}")
                entry_idx = ei if entry_idx is None else entry_idx
    for line in resume.education + resume.projects:
        if any(re.search(p, line, re.I) for p in patterns):
            hits.append(line[:140])
    return hits[:3], entry_idx


def detect_gaps(resume: Resume, profile: TargetProfile,
                breakdown: dict, max_gaps: int = MAX_QUESTIONS) -> list[GapArea]:
    """Missing skills/tools causing the score gap, ranked by profile priority."""
    gaps: list[GapArea] = []
    # Tools carry more score weight — consider them first, in profile rank order.
    missing_tools = [t for t in profile.tools if t in breakdown["tools_missing"]]
    missing_skills = [s for s in profile.skills if s in breakdown["skills_missing"]]
    for kind, terms in (("tool", missing_tools), ("skill", missing_skills)):
        for term in terms:
            spec = _GAP_MAP.get(term)
            patterns = spec["hints"] if spec else []
            hints, ei = _hint_lines(resume, patterns) if patterns else ([], None)
            gaps.append(GapArea(term=term, kind=kind, hints=hints, entry_index=ei))
            if len(gaps) >= max_gaps:
                return gaps
    return gaps


def generate_questions(gaps: list[GapArea], resume: Resume) -> list[Question]:
    """One targeted question per gap area, hint-anchored where possible.

    Gaps that render to the same question body (e.g. aws/azure/gcp all anchored
    on the same Cloud Computing coursework line) are merged into one question
    covering multiple gap skills.
    """
    questions: list[Question] = []
    seen_bodies: dict[str, Question] = {}
    for gap in gaps:
        spec = _GAP_MAP.get(gap.term)
        template = (spec["questions"][0] if spec and spec["questions"]
                    else _GENERIC_QUESTION)
        role = company = hint = ""
        if gap.entry_index is not None:
            entry = resume.experience[gap.entry_index]
            role, company = entry.title, entry.company
        if gap.hints:
            hint = gap.hints[0].split(": ", 1)[-1]
        text = template.format(term=gap.term, role=role, company=company,
                               hint=hint)
        # Hint-less gaps for named tools get the generic personal-project form
        # when the template requires context we don't have.
        if not gap.hints and spec and "{company}" in template:
            text = _GENERIC_QUESTION.format(term=gap.term)
        body_key = text.replace(gap.term, "{term}")
        if body_key in seen_bodies:
            existing = seen_bodies[body_key]
            existing.gap_skill += f" / {gap.term}"
            continue
        q = Question(id=f"q{len(questions) + 1}", gap_skill=gap.term, text=text,
                     entry_index=gap.entry_index)
        seen_bodies[body_key] = q
        questions.append(q)
    return questions


def evaluate_answer(question: Question, answer: str) -> dict:
    """Classify an answer and draft a bullet ONLY from what the user stated."""
    record = {"id": question.id, "gap_skill": question.gap_skill,
              "question_asked": question.text, "user_answer": answer,
              "new_bullet_draft": "", "confidence": "low",
              "status": "not_applicable", "target_section": None}

    if _NEGATIVE_RE.search(answer) or len(answer.strip()) < 15:
        record["confidence"] = "low"
        return record  # never force a false fit — log as unaddressed gap

    has_number = bool(_NUMBER_RE.search(answer))
    mentions_gap = question.gap_skill.lower() in answer.lower()
    detailed = len(answer) >= 120

    if has_number and (mentions_gap or detailed):
        record["confidence"] = "high"
    elif detailed or (has_number and mentions_gap):
        record["confidence"] = "medium"
    else:
        record["confidence"] = "low"
        record["status"] = "needs_more_detail"
        record["new_bullet_draft"] = (
            "FOLLOW-UP NEEDED: roughly how many records/users, or how often "
            "did it run?")
        return record

    record["new_bullet_draft"] = _draft_bullet(answer)
    record["status"] = "added"
    record["target_section"] = (
        f"experience[{question.entry_index}]" if question.entry_index is not None
        else "projects")
    return record


_ACTION_VERBS = ("built", "developed", "designed", "automated", "created",
                 "implemented", "engineered", "led", "improved", "reduced",
                 "increased", "streamlined", "wrote", "parsed", "uploaded",
                 "ran", "made", "used", "processed")


def _draft_bullet(answer: str) -> str:
    """Trim the user's own statement into bullet form. No content is added —
    the user reviews/edits the draft before it is kept (status is reviewable)."""
    text = re.sub(r"\s+", " ", answer.strip())
    text = re.sub(r"(?i)^(yes|yeah|yep|sure|so|well|actually|honestly)[,.\s—–-]*",
                  "", text)
    sentences = re.split(r"(?<=[.!?])\s+", text)
    text = " ".join(sentences[:2]).strip()
    # Drop conversational preamble: start at the first action verb after "I".
    m = re.search(r"(?i)\bI\s+(" + "|".join(_ACTION_VERBS) + r")\b", text)
    if m:
        text = text[m.start(1):]
    if not re.match(r"(?i)^(" + "|".join(_ACTION_VERBS) + r")\b", text):
        text = "built " + text
    text = text[0].upper() + text[1:]
    if not text.endswith("."):
        text += "."
    return text


def _token_set(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{3,}", text.lower()))


def merge_bullet(resume: Resume, record: dict) -> bool:
    """Attach an 'added' bullet to its target section. Returns True if merged.

    Skips bullets that substantially duplicate an existing one (>0.8 Jaccard
    token overlap) — restating a fact already on the resume adds nothing.
    """
    if record["status"] != "added" or not record["new_bullet_draft"]:
        return False
    draft_tokens = _token_set(record["new_bullet_draft"])
    existing = [b for e in resume.experience for b in e.bullets] + resume.projects
    for old in existing:
        old_tokens = _token_set(old)
        union = draft_tokens | old_tokens
        if union and len(draft_tokens & old_tokens) / len(union) > 0.8:
            return False
    section = record.get("target_section") or "projects"
    m = re.match(r"experience\[(\d+)\]", section)
    if m and int(m.group(1)) < len(resume.experience):
        resume.experience[int(m.group(1))].bullets.append(record["new_bullet_draft"])
    else:
        resume.projects.append(record["new_bullet_draft"])
    return True


def run_intake(resume: Resume, profile: TargetProfile, breakdown: dict,
               answers: dict[str, str] | None = None) -> tuple[list[dict], list[Question]]:
    """Detect gaps, generate questions, and evaluate provided answers.

    `answers` maps question id -> answer text. Unanswered questions are
    returned so the caller (chat agent or CLI) can ask them one at a time.
    """
    gaps = detect_gaps(resume, profile, breakdown)
    questions = generate_questions(gaps, resume)
    records = [evaluate_answer(q, answers[q.id]) for q in questions
               if answers and q.id in answers]
    return records, questions
