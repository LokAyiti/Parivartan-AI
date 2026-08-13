# Parivartan AI

AI-powered resume tailoring: upload your resume + one target job description + a city, get back a fully rewritten, ATS-scored (≥90%) resume with every change flagged and traceable to a real fact in your original resume.

## Quick start (offline demo — no credentials needed)

```bash
pip install -r requirements.txt
python -m parivartan.cli \
    --resume examples/sample_resume.txt \
    --jd examples/seed_jd.txt \
    --city "Austin, TX" \
    --worked-example examples/worked_example.json \
    --offline-jds examples/jds \
    --mode strict
```

Outputs land in `output/`:
- `tailored_resume.docx` — ATS-friendly (single column, no tables/graphics)
- `change_report.md` — final ATS score, JDs used, keywords matched/missing, every change with before/after and review flags

## Full setup (live scraping + LLM rewriting)

```bash
pip install -r requirements.txt
pip install "scrapling[fetchers]"
scrapling install   # downloads stealth browsers

export AZURE_OPENAI_ENDPOINT="https://<your>.openai.azure.com/"
export AZURE_OPENAI_API_KEY="..."
export AZURE_OPENAI_DEPLOYMENT="gpt-4o"
```

Then run without `--offline-jds` (optionally passing `--posting-url <url>` for known postings).

## How it works

1. **Scrape** ~10–12 same-title postings in your target city via [Scrapling](https://github.com/D4Vinci/Scrapling) — `StealthyFetcher` for JS-heavy boards, concurrent `Spider` with robots.txt compliance, dedupe by title+company.
2. **Aggregate** all JDs into one target profile: role title, seniority, ranked skills/tools, responsibilities.
3. **Realign** the headline (strict vs aggressive mode — historical job titles are never fabricated, all changes flagged).
4. **Rewrite** the entire resume — summary, skills, all bullets — calibrated against your worked example, structured as Action + Tool/Method + Quantifiable Impact.
5. **Score** against the target profile and loop until ≥90%.

Ethics gate: any rewrite containing a number or named entity not present in your original resume is rejected automatically.

See `docs/ARCHITECTURE.md` for the full design, scoring formula, and limitations.

## Calibrating with your own worked example

`examples/worked_example.json` ships with a hand-written Embedded Engineer → Data Engineer calibration example. Replace it with your own (the loader refuses placeholder values):

```json
{
  "original_bullet": "your real bullet",
  "target_jd_line": "the JD requirement it maps to",
  "ideal_rewrite": "your hand-written ideal rewrite"
}
```
