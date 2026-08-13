"""Aggregate scraped JDs into a single TargetProfile."""
from __future__ import annotations

import re
from collections import Counter
from .models import JobPosting, TargetProfile

# Curated vocabularies — extend per domain. Lowercase; matched on word stems.
SKILL_VOCAB = [
    "etl", "elt", "data pipeline", "data modeling", "data warehousing",
    "data engineering", "data integration", "data quality", "data governance",
    "batch processing", "stream processing", "real-time", "orchestration",
    "ci/cd", "unit testing", "debugging", "automation", "scripting",
    "version control", "agile", "monitoring", "optimization", "scalability",
    "api", "rest", "cloud", "distributed systems", "embedded", "firmware",
]
TOOL_VOCAB = [
    "python", "sql", "spark", "pyspark", "databricks", "airflow", "kafka",
    "dbt", "snowflake", "redshift", "bigquery", "azure", "aws", "gcp",
    "delta lake", "hadoop", "docker", "kubernetes", "git", "linux",
    "terraform", "pandas", "numpy", "scala", "java", "c++", "tableau",
    "power bi", "looker", "postgres", "mysql", "mongodb", "redis",
]
STOPWORDS = set("""
a an the and or of to in for with on at by from as is are was were be been
you your we our they their this that these those it its will would can could
should must have has had do does did not no nor but if then than so such
into over under between within across per via etc about against during
work working team teams role job candidate ability strong plus years year
experience experienced knowledge skills skill including include includes
""".split())

_RESP_VERBS = ("design", "build", "develop", "maintain", "implement", "optimize",
               "automate", "deploy", "monitor", "collaborate", "own", "lead",
               "architect", "ingest", "transform", "migrate", "troubleshoot")
_SENIORITY_RE = re.compile(
    r"(\d+)\s*\+?\s*(?:years?|yrs?)|\b(senior|sr\.?|lead|principal|staff|junior|mid[- ]level)\b",
    re.I)


def _stem_match(text: str, term: str) -> bool:
    """Word-boundary match tolerant of simple plural/-ing forms (suffix per word)."""
    pat = r"\b" + r"\s+".join(re.escape(w) + r"[\w/+.-]*" for w in term.split()) + r"\b"
    return re.search(pat, text, re.I) is not None


def _extract_seniority(text: str) -> str | None:
    m = _SENIORITY_RE.search(text)
    if not m:
        return None
    if m.group(1):
        return f"{m.group(1)}+ years"
    return m.group(2).lower().replace("sr.", "senior")


def aggregate(seed: JobPosting, postings: list[JobPosting],
              top_n_keywords: int = 40) -> TargetProfile:
    """Combine the seed JD + scraped JDs into one target profile."""
    all_posts = [seed] + postings
    texts = [p.description for p in all_posts]
    blob = " \n".join(texts).lower()

    skill_hits = {s: sum(1 for t in texts if _stem_match(t.lower(), s))
                  for s in SKILL_VOCAB if _stem_match(blob, s)}
    tool_hits = {t: sum(1 for x in texts if _stem_match(x.lower(), t))
                 for t in TOOL_VOCAB if _stem_match(blob, t)}

    # Frequency-ranked by how many distinct JDs mention the term.
    skills = sorted(skill_hits, key=skill_hits.get, reverse=True)
    tools = sorted(tool_hits, key=tool_hits.get, reverse=True)

    # Responsibility phrases: sentences starting with a responsibility verb.
    resp_counter: Counter[str] = Counter()
    for text in texts:
        for sent in re.split(r"[.\n;•]", text):
            sent = re.sub(r"\s+", " ", sent.strip(" -"))
            first = sent.split(" ", 1)[0].lower() if sent else ""
            if first in _RESP_VERBS and 20 < len(sent) < 220:
                resp_counter[sent] += 1
    responsibilities = [s for s, _ in resp_counter.most_common(15)]

    # Seniority: most common explicit signal across JDs.
    seniorities = [s for t in texts if (s := _extract_seniority(t))]
    seniority = Counter(seniorities).most_common(1)[0][0] if seniorities else "unspecified"

    # General keyword frequency (document-frequency across JDs).
    df: Counter[str] = Counter()
    for t in texts:
        for tok in set(re.findall(r"[a-z][a-z0-9/+.-]{2,}", t.lower())):
            if tok not in STOPWORDS:
                df[tok] += 1
    keywords = dict(df.most_common(top_n_keywords))

    # Role title: modal normalized posting title.
    titles = Counter(re.sub(r"\s*\|.*$", "", p.title).strip() for p in all_posts)
    role_title = titles.most_common(1)[0][0]

    return TargetProfile(role_title=role_title, seniority=seniority,
                         skills=skills, tools=tools,
                         responsibilities=responsibilities, keywords=keywords,
                         postings=all_posts)
