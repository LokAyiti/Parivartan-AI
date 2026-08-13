# Parivartan AI — System Architecture

> Project coding guidelines follow the four Karpathy-style principles from
> `multica-ai/andrej-karpathy-skills`: Think Before Coding, Simplicity First,
> Surgical Changes, Goal-Driven Execution (see `CLAUDE.md`).

## Pipeline overview

```
┌─────────────┐   ┌──────────────────────────┐
│ Resume file │   │ Seed JD + target city    │
│ PDF/DOCX/TXT│   │ + optional posting URLs  │
└──────┬──────┘   └────────────┬─────────────┘
       │                       │
       ▼                       ▼
┌──────────────┐   ┌────────────────────────────────────┐
│ resume_parser│   │ scraper.py                         │
│  → Resume    │   │  StealthyFetcher (JS-heavy boards) │
│  (structured)│   │  Spider (concurrent, robots.txt,   │
└──────┬───────┘   │  dedupe title+company, cap 10-12)  │
       │           └───────────────┬────────────────────┘
       │                           ▼
       │                  ┌─────────────────┐
       │                  │ aggregator.py   │
       │                  │  → TargetProfile│
       │                  │  role title,    │
       │                  │  seniority,     │
       │                  │  skills, tools, │
       │                  │  responsibilities│
       │                  └────────┬────────┘
       │                           │
       ▼                           ▼
┌─────────────────────────────────────────────┐
│ rewrite.py                                   │
│  Step 3: headline realignment (strict vs     │
│          aggressive, always flagged)         │
│  Step 4: full rewrite — summary, skills,     │
│          ALL bullets; worked-example few-shot│
│          calibration; Action+Tool+Impact     │
│  Ethics gate: validate_bullet() rejects any  │
│  number/entity not in the original resume    │
└──────────────────┬──────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────┐
│ ats.py — score → rewrite weakest → re-score │
│ loop until ≥ 90% (max 3 iterations)          │
└──────────────────┬──────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────┐
│ export.py                                    │
│  tailored_resume.docx (ATS-friendly, single  │
│  column, no tables/graphics)                 │
│  change_report.md (score, JDs used, keywords │
│  matched/missing, every change flagged)      │
└─────────────────────────────────────────────┘
```

## Module responsibilities

| Module | Responsibility |
|---|---|
| `models.py` | Dataclasses: `Resume`, `JobPosting`, `TargetProfile`, `Change`, `ChangeReport` |
| `scraper.py` | Scrapling-based JD scraping: `StealthyFetcher` for LinkedIn/Indeed/Glassdoor, `Spider` with `robots_txt_obey=True`, `download_delay`, dedupe by (title, company), cap of 12 postings/run. `load_offline_jds()` is the offline fixture loader for tests/dev. |
| `aggregator.py` | N JDs → one `TargetProfile`: modal role title, seniority signal, frequency-ranked skills/tools (curated vocab), responsibility phrases, keyword document-frequency. |
| `resume_parser.py` | PDF (`pypdf`) / DOCX (`python-docx`) / TXT → structured `Resume`. Heading-keyword section detection; date-range lines start new experience entries. |
| `rewrite.py` | Rewriting backends + ethics. `AzureOpenAIRewriter` (few-shot from `worked_example.json`); `HeuristicRewriter` offline fallback. `validate_bullet()` enforces traceability. `realign_headline()` implements strict/aggressive modes. |
| `ats.py` | Scoring formula + iteration loop (`score`, `weakest_component`, `iterate`). |
| `export.py` | ATS-friendly DOCX export; Markdown change report. |
| `pipeline.py` | Orchestrates steps 1–5, runs the final ethics gate, writes outputs. |
| `cli.py` | `python -m parivartan.cli ...` |

## ATS scoring formula

```
score = 100 × (0.40 × hard_skill_coverage
             + 0.25 × tool_coverage
             + 0.15 × responsibility_term_coverage
             + 0.10 × tfidf_cosine(resume, aggregated JDs)
             + 0.10 × title_alignment)
```

- **coverage(X)** — fraction of target-profile terms of type X present in the resume, with stem-tolerant matching (`_stem_match`).
- **tfidf_cosine** — stdlib-only TF-IDF cosine between the full resume text and the concatenated JD blob; a cheap proxy for embedding similarity. Swap in Azure OpenAI embeddings when credentials exist.
- **title_alignment** — 1.0 when the headline contains the target role title or a known synonym (e.g. "ETL developer" for "Data Engineer").
- **Iteration**: below 90%, `weakest_component()` picks the component with the largest weighted loss; only the sections driving that component are re-rewritten (bullets/summary for skill/tool/TF-IDF gaps, headline for title gaps), then re-scored. Max 3 iterations.

## Title realignment modes

| Mode | Headline | Historical job titles |
|---|---|---|
| **strict** | original preserved, target role appended: `"Embedded Engineer — targeting Data Engineer"` | never touched |
| **aggressive** | target title prepended: `"Data Engineer \| Embedded Engineer"` | never touched |

Both modes emit a `Change(kind="title", needs_review=True)` — title changes are **always** flagged in the change report, never silent.

## Ethics guarantees (acceptance criteria)

1. `extract_facts()` collects every number and capitalized entity in the original resume; `validate_bullet()` rejects rewrites containing anything outside that set — enforced in `pipeline.run()` *after* the rewrite loop, so a bad LLM output fails the run instead of reaching the user.
2. Historical job titles, employers, dates, degrees are structurally out of scope for the rewriter — only bullets, summary, skills, and the headline are mutable.
3. Every change carries `before`, `after`, `reason`, and `traceable_source` into the change report.
4. The run exits non-zero when the final ATS score is < 90%.

## Calibration with the worked example

`examples/worked_example.json` is the few-shot ground truth:

```json
{
  "original_bullet": "...",
  "target_jd_line": "...",
  "ideal_rewrite": "..."
}
```

`load_worked_example()` **refuses to run with placeholder values** — the pipeline cannot be calibrated on `[PASTE ...]` stubs. The LLM system prompt embeds the example so every rewrite follows the same tone, structure, and technical honesty. When you onboard a new role family, write one hand-crafted example first and eyeball the first run's change report against it before trusting the loop.

## Live scraping notes

- Install: `pip install "scrapling[fetchers]" && scrapling install` (downloads browsers for `StealthyFetcher`).
- LinkedIn/Indeed actively block datacenter IPs; `StealthyFetcher` handles Cloudflare-class walls, but expect to need residential proxies (`ProxyRotator`) for volume. The cap of 12 postings/run is deliberate.
- robots.txt is respected via `robots_txt_obey=True`; some boards disallow scraping entirely — honor that and prefer their official APIs or manually saved JD text via `--offline-jds`.

## The ≥90% gate vs. no-fabrication — an honest tension

The spec requires both "ATS score ≥ 90% before returning output" and "never invent tools or experience". For a **career-change resume** these conflict: an Embedded Engineer's history contains no Databricks, Airflow, Kafka, or Delta Lake, and no honest rewording can add them. The demo converges at ~62% — that *is* the truthful ceiling for this resume against this target profile.

Design resolution:

1. The loop always converges to the **honest maximum** rather than fabricating its way to 90%.
2. Below 90%, the CLI exits non-zero and the change report lists `keywords_missing` — the gap is surfaced to the user as a skills-gap signal ("consider a bridge project/certification"), never papered over.
3. A target term may only be *named* when the original bullet already describes that activity (`allowed_surfaced_terms`, trigger-gated) or is a canonical alias of a named technology (`PySpark` → `Spark`). Anything else introduced by an LLM is **reverted** by the ethics gate and logged.
4. Reaching ≥90% is realistic for adjacent-role resumes (e.g. Analytics Engineer → Data Engineer) or after the user adds truthful material; the gate mechanism stays identical.

## Ground-truth variant audit (real resumes)

`examples/audit_variants.py` applies the traceability criterion to the three supplied PDFs (base Embedded/Validation resume, Variant A "AI Engineer", Variant B "Analyst/Developer"):

| Variant | Skills vocabulary traceable to base | Untraceable entities/numbers |
|---|---|---|
| A (AI Engineer) | 22/174 (13%) | 179 |
| B (Analyst/Developer) | 24/135 (18%) | 161 |

The variants also use different employers for identical date ranges (PepsiCo/SourceIQ/Infosys/Prodapt vs Fluence/NanoGraf/IDPH/RN Embedded), different job titles, different contact details, and "6+ years" vs the base's "4+ years". Under the spec's own constraints ("never fabricate employers, dates, degrees, certifications, or history"), Variant A/B **cannot** be produced from the base resume by rewording alone — they are new-fact documents, not reframes. Parivartan therefore calibrates only on the variants' *legitimate* patterns:

- headline realignment to the target role (flagged, `needs_review`)
- location reframed to the target market (flagged, `needs_review`)
- bullet-level emphasis/terminology shifts with every number and entity preserved (`examples/worked_examples.json` multi-family few-shot set: `data/ai`, `backend/api`, `generic`)

Running the pipeline on the real base resume (target: Data Engineer, Chicago) converges at ~55% ATS with 100% fact traceability — the honest ceiling *from the document alone*. The intake module exists to raise that ceiling truthfully.

## Intake interview module (`intake.py`)

Runs after the first score loop when the score is below 90% and the gap is missing skills/tools rather than wording:

1. **Gap detection** — `detect_gaps()` diffs the target profile against the scored resume (missing tools first by score weight, then skills), capped at 7 gaps/session.
2. **Hint anchoring** — each gap skill has hint patterns (`_GAP_MAP`): e.g. `airflow` → CI/Jenkins bullets, `aws/azure/gcp` → the "Cloud Computing" coursework line, `kafka` → streaming/telemetry bullets. Questions name the specific role/company/coursework line they spring from. Gaps rendering to the same question body (e.g. aws/azure/gcp on one coursework line) are merged into one question.
3. **One-at-a-time flow** — questions are dumped to `output/intake_questions.json`; answers come back via `--intake-answers file.json` (chat agent or CLI asks them one at a time).
4. **Fact validation** — `evaluate_answer()` classifies each answer:
   - negative/uncertain ("only read about it") → `not_applicable`, no bullet, gap logged as unaddressed
   - vague/thin → `needs_more_detail` with a follow-up prompt ("roughly how many records / how often?")
   - detailed with numbers/tools → `added` (confidence high/medium), draft bullet cites the question/answer it came from
5. **Merge-back** — `merge_bullet()` attaches drafts to the hinted experience entry (or projects), skipping near-duplicates (>0.8 Jaccard token overlap — restating an existing fact adds nothing). User answers join the fact base, the rewrite loop and ethics gate re-run, and the change report shows initial vs recalculated score plus every Q/A and its status.

Every intake change is `needs_review=True`: the user approves/edits each surfaced bullet before export.

Demo: `python -m parivartan.cli ... --intake-answers examples/intake_answers.demo.json` — on the real base resume this lifted the score from 55.3% → 62.8%, with the two negative answers ("never used Spark/Databricks") correctly producing **no** bullets.

## Known limitations

- `HeuristicRewriter` exists to make the pipeline testable offline; its output quality is not production-grade. Real rewriting needs the Azure OpenAI backend.
- Resume section detection is heading-based; two-column or heavily formatted resumes parse poorly (ironically the same weakness ATS systems have).
- The skill/tool vocabulary is curated for data engineering; extend `SKILL_VOCAB` / `TOOL_VOCAB` per domain.
