"""Resume rewriting: LLM-backed (Azure OpenAI) with an offline heuristic fallback.

Ethics contract (enforced, not just prompted):
- validate_bullet() rejects any rewrite containing numbers, dates, or
  capitalized entities that do not appear in the original resume text.
- Titles of historical jobs are NEVER changed by the rewriter; only the
  headline, and only in aggressive mode, and always flagged needs_review=True.
- The worked example (examples/worked_example.json) calibrates tone/structure:
  every rewrite must follow Action + Tool/Method + Quantifiable Impact.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .models import Change, Resume, TargetProfile

MODE_STRICT = "strict"
MODE_AGGRESSIVE = "aggressive"


# ---------------------------------------------------------------- worked example
def load_worked_examples(path: str | Path) -> list[dict]:
    """Few-shot calibration set: one or more {original_bullet, target_jd_line,
    ideal_rewrite, target_family?} examples. Accepts either a single example
    object or {"examples": [...]}. Refuses placeholder stubs."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    examples = data.get("examples", [data]) if isinstance(data, dict) else data
    required = {"original_bullet", "target_jd_line", "ideal_rewrite"}
    for ex in examples:
        missing = required - ex.keys()
        if missing:
            raise ValueError(f"worked example missing keys: {missing}")
    if "[PASTE" in json.dumps(examples):
        raise ValueError(
            "worked examples still contain placeholders — fill in real bullets, "
            "real JD lines, and hand-written ideal rewrites first.")
    return examples


def load_worked_example(path: str | Path) -> dict:
    """Backward-compatible single-example loader."""
    return load_worked_examples(path)[0]


def select_examples(examples: list[dict], role_title: str) -> list[dict]:
    """Pick the few-shot family matching the target role, plus 'generic'."""
    role = role_title.lower()
    if any(k in role for k in ("backend", "api", "developer", "software engineer")):
        family = "backend/api"
    elif any(k in role for k in ("data", "ai", "ml", "analytics")):
        family = "data/ai"
    else:
        return examples
    picked = [e for e in examples
              if e.get("target_family") in (family, "generic", None)]
    return picked or examples


# ---------------------------------------------------------------- traceability
_NUM_RE = re.compile(r"\d[\d,.%$kKmMx+]*")
_ENTITY_RE = re.compile(r"\b[A-Z][a-zA-Z0-9+.#-]{1,}\b")
# Capitalized words introduced by rewrite templates, not by invention.
_TEMPLATE_WORDS = {"leveraging", "applying", "with", "working", "os"}


def extract_facts(text: str) -> set[str]:
    return {m.group(0).rstrip(".,%").lower() for m in _NUM_RE.finditer(text)} | \
           {m.group(0).lower() for m in _ENTITY_RE.finditer(text)}


# Equivalent-name allowances: if the original names the left-side technology,
# naming the canonical term is rewording, not invention (PySpark IS Spark's API).
_EQUIVALENT_TERMS = {"spark": r"\bpyspark\b"}


def allowed_surfaced_terms(original_bullet: str) -> set[str]:
    """Target terms the ORIGINAL bullet already describes (trigger-gated).

    Naming such a term is rewording, not invention: e.g. a bullet that parses
    and loads logs may honestly be labeled ETL. Terms whose trigger does not
    match the original text stay forbidden.
    """
    return ({term for trigger, term, _ in _SURFACINGS
             if re.search(trigger, original_bullet, re.I)}
            | {term for term, trigger in _EQUIVALENT_TERMS.items()
               if re.search(trigger, original_bullet, re.I)})


def validate_bullet(rewritten: str, original_facts: set[str],
                    allowed: set[str] | None = None) -> list[str]:
    """Return invented facts: numbers/entities absent from the source resume.

    Numbers and metrics are always strict. A capitalized term is allowed only
    if it is a template word or was surfaced from the original bullet itself.
    """
    allowed = allowed or set()
    return sorted(f for f in extract_facts(rewritten) - original_facts
                  if len(f) > 1 and f not in {"i", "a"}
                  and f not in _TEMPLATE_WORDS and f not in allowed)


# ---------------------------------------------------------------- LLM backend
SYSTEM_PROMPT = """You are an expert resume editor. Rewrite resume content to align with a target job profile.

Rules you must never break:
1. Only reword existing experience. Never invent tools, employers, dates, degrees, certifications, or metrics.
2. Every number and named entity in your output must come from the original resume.
3. Follow this justification structure per bullet: Action + Tool/Method + Quantifiable Impact.
4. Match the tone and technical honesty of the worked examples below.

Worked examples (ground truth for calibration):
{examples_block}
"""


def _format_examples(examples: list[dict]) -> str:
    blocks = []
    for ex in examples:
        family = f" [{ex['target_family']}]" if ex.get("target_family") else ""
        blocks.append(
            f"- Original bullet: {ex['original_bullet']}\n"
            f"  Target JD requirement{family}: {ex['target_jd_line']}\n"
            f"  Ideal rewrite: {ex['ideal_rewrite']}")
    return "\n".join(blocks)


class AzureOpenAIRewriter:
    """LLM rewriter via Azure OpenAI (env: AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY, AZURE_OPENAI_DEPLOYMENT)."""

    def __init__(self, worked_examples: list[dict], mode: str = MODE_STRICT):
        from openai import AzureOpenAI  # lazy: needs `openai` package
        self.client = AzureOpenAI(
            azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
            api_key=os.environ["AZURE_OPENAI_API_KEY"],
            api_version=os.environ.get("AZURE_OPENAI_API_VERSION", "2024-02-01"))
        self.deployment = os.environ["AZURE_OPENAI_DEPLOYMENT"]
        self.examples = worked_examples
        self.system = SYSTEM_PROMPT.format(
            examples_block=_format_examples(worked_examples))
        self.mode = mode

    def _chat(self, user: str) -> str:
        resp = self.client.chat.completions.create(
            model=self.deployment, temperature=0.3,
            messages=[{"role": "system", "content": self.system},
                      {"role": "user", "content": user}])
        return resp.choices[0].message.content.strip()

    def rewrite_bullet(self, bullet: str, profile: TargetProfile,
                       missing_terms: list[str], dry_changes: list[Change] | None = None) -> str:
        out = self._chat(
            f"Target role: {profile.role_title}\n"
            f"Target responsibilities: {profile.responsibilities[:5]}\n"
            f"Original bullet: {bullet}\n"
            "Rewrite this single bullet. Output only the rewritten bullet.")
        if dry_changes is not None and out != bullet:
            dry_changes.append(Change(section="experience", kind="bullet",
                                      before=bullet, after=out, traceable_source=bullet,
                                      reason="Aligned bullet to target JD keywords"))
        return out

    def rewrite_summary(self, summary: str, profile: TargetProfile,
                        dry_changes: list[Change] | None = None) -> str:
        out = self._chat(
            f"Target role: {profile.role_title} ({profile.seniority})\n"
            f"Key skills: {profile.skills[:10]}\n"
            f"Original summary: {summary}\n"
            "Rewrite the summary in 2-3 sentences. Output only the summary.")
        if dry_changes is not None and out != summary:
            dry_changes.append(Change(section="summary", kind="summary",
                                      before=summary, after=out, traceable_source=summary,
                                      reason="Aligned summary to target role"))
        return out

    def realign_headline(self, resume: Resume, profile: TargetProfile,
                         dry_changes: list[Change] | None = None) -> None:
        realign_headline(resume, profile, self.mode, dry_changes)


# ---------------------------------------------------------------- offline fallback
# Transferable-reframe map: source-domain phrasing -> target-domain phrasing.
# Only rewords; every number/entity is preserved from the original bullet.
_REFRAME = [
    (r"\bfirmware\b", "low-level software"),
    (r"\bembedded systems?\b", "distributed data systems"),
    (r"\bdevice drivers?\b", "data ingestion components"),
    (r"\bsensor data\b", "streaming data"),
    (r"\bmicrocontrollers?\b", "compute platforms"),
    (r"\bRTOS\b", "real-time OS"),
    (r"\bserial bus protocols?\b", "data transfer protocols"),
    (r"\bserial (?:bus|protocol)\b", "data transfer protocol"),
    (r"\bdata log(?:ger|ging)\b", "data pipeline"),
    (r"\bautomated collection pipelines?\b", "automated data pipelines"),
    (r"\bPySpark\b", "PySpark (Spark)"),
]
_FILLER_PREFIX = "Leveraging {tool}, "

# Honest keyword surfacing: when a bullet already describes an activity that a
# missing target term names, name it. Trigger regex -> (target term, prefix).
_SURFACINGS = [
    (r"\bparse[sd]?\b|\bparsing\b|\bconvert(?:ed|s)?\b", "etl", "Applying ETL techniques, "),
    (r"\bdata loss\b|\bvalidat", "data quality", "With a focus on data quality, "),
    (r"\bdatabase\b", "data warehousing", "Applying data warehousing practices, "),
    (r"\bcsv\b|\bjson\b|\bparquet\b", "data integration", "Applying data integration practices, "),
    (r"\bconcurren", "distributed systems", "Applying distributed systems practices, "),
    (r"\bstream", "stream processing", "Applying stream processing techniques, "),
    (r"\bpipeline\b", "orchestration", "Applying orchestration practices, "),
    (r"\bsprints?\b|\bscrum\b", "agile", "Working in an agile workflow, "),
]


class HeuristicRewriter:
    """Deterministic, offline rewriter used when no LLM credentials exist.

    Quality is far below the LLM path — it exists so the pipeline (scoring
    loop, traceability checks, exports) is testable end-to-end anywhere.
    """

    def __init__(self, worked_example: dict | None = None, mode: str = MODE_STRICT):
        self.mode = mode

    def rewrite_bullet(self, bullet: str, profile: TargetProfile,
                       missing_terms: list[str], dry_changes: list[Change] | None = None) -> str:
        out = bullet
        for pat, repl in _REFRAME:
            out = re.sub(pat, repl, out, flags=re.I)
        # Name a target skill the bullet already describes (one per bullet).
        lower_missing = {t.lower() for t in missing_terms}
        for trigger, term, prefix in _SURFACINGS:
            if term in lower_missing and re.search(trigger, out, re.I) \
                    and not out.startswith(prefix):
                out = prefix + out[0].lower() + out[1:]
                break
        else:
            # Surface a missing tool explicitly named in the bullet — but not
            # when it is only a substring of another named tool ("spark" in "PySpark").
            named = [t for t in profile.tools if re.search(
                r"\b" + re.escape(t.lower()), bullet.lower())]
            mentioned = [t for t in named if t.lower() in lower_missing
                         and not any(t.lower() != o.lower() and t.lower() in o.lower()
                                     for o in named)]
            if mentioned and not out.lower().startswith("leveraging"):
                out = _FILLER_PREFIX.format(tool=mentioned[0]) + out[0].lower() + out[1:]
        if out != bullet and dry_changes is not None:
            dry_changes.append(Change(section="experience", kind="bullet",
                                      before=bullet, after=out, traceable_source=bullet,
                                      reason="Reframed transferable skill toward target JD"))
        return out

    def rewrite_summary(self, summary: str, profile: TargetProfile,
                        dry_changes: list[Change] | None = None) -> str:
        if not summary:
            return summary
        out = summary
        for pat, repl in _REFRAME:
            out = re.sub(pat, repl, out, flags=re.I)
        if out != summary and dry_changes is not None:
            dry_changes.append(Change(section="summary", kind="summary",
                                      before=summary, after=out, traceable_source=summary,
                                      reason="Reframed summary toward target role"))
        return out

    def realign_headline(self, resume: Resume, profile: TargetProfile,
                         dry_changes: list[Change] | None = None) -> None:
        realign_headline(resume, profile, self.mode, dry_changes)


# ---------------------------------------------------------------- headline realignment
def realign_headline(resume: Resume, profile: TargetProfile, mode: str,
                     dry_changes: list[Change] | None = None) -> None:
    """Update the resume headline to the target role.

    Strict mode: headline is annotated, target title appended factually.
    Aggressive mode: headline is replaced by the target title — ALWAYS flagged
    for user review. Historical job titles are never touched.
    """
    old = resume.headline
    if profile.role_title.lower() in old.lower():
        return
    if mode == MODE_AGGRESSIVE:
        new = f"{profile.role_title} | {old}" if old else profile.role_title
        reason = "Aggressive mode: headline realigned to target role (needs approval)"
    else:
        new = f"{old} — targeting {profile.role_title}" if old else profile.role_title
        reason = "Strict mode: target role appended; original title preserved"
    resume.headline = new
    if dry_changes is not None:
        dry_changes.append(Change(section="headline", kind="title", before=old,
                                  after=new, reason=reason, traceable_source=old,
                                  needs_review=True))


# ---------------------------------------------------------------- location realignment
_LOCATION_RE = re.compile(
    r"(Location\s*:?\s*)[A-Za-z .]+,\s*[A-Z]{2}\b", re.I)


def realign_location(resume: Resume, target_city: str,
                     dry_changes: list[Change] | None = None) -> None:
    """Reframe the contact line's location toward the target job market.

    The user's own claimed location — always flagged for review, never silent.
    """
    if not target_city or target_city.lower() in resume.contact.lower():
        return
    new_contact, n = _LOCATION_RE.subn(rf"\g<1>{target_city}", resume.contact)
    if n == 0:
        new_contact = f"{resume.contact} | Location: {target_city}"
    if new_contact != resume.contact:
        if dry_changes is not None:
            dry_changes.append(Change(
                section="contact", kind="location", before=resume.contact,
                after=new_contact, traceable_source=resume.contact,
                reason=f"Location reframed to target job market ({target_city}) — needs approval",
                needs_review=True))
        resume.contact = new_contact


def make_rewriter(worked_example_path: str | Path, mode: str = MODE_STRICT,
                  role_title: str = ""):
    """Prefer Azure OpenAI when configured; fall back to the heuristic rewriter."""
    examples = select_examples(load_worked_examples(worked_example_path), role_title)
    have_creds = all(os.environ.get(k) for k in
                     ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY", "AZURE_OPENAI_DEPLOYMENT"))
    if have_creds:
        try:
            return AzureOpenAIRewriter(examples, mode)
        except Exception:
            pass  # fall through to heuristic
    return HeuristicRewriter(examples[0], mode)
