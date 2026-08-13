"""Command-line interface for Parivartan AI.

Example (offline, no Azure creds, no Scrapling needed):
    python -m parivartan.cli --resume examples/sample_resume.txt \
        --jd examples/seed_jd.txt --city "Austin, TX" \
        --worked-example examples/worked_example.json \
        --offline-jds examples/jds --mode strict
"""
from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="parivartan",
                                description="AI-powered resume tailoring tool")
    p.add_argument("--resume", required=True, help="PDF / DOCX / TXT resume")
    p.add_argument("--jd", required=True, help="Seed job description (text file)")
    p.add_argument("--city", required=True, help="Target city/location")
    p.add_argument("--worked-example", required=True,
                   help="Calibration JSON: original bullet, JD line, ideal rewrite")
    p.add_argument("--mode", choices=["strict", "aggressive"], default="strict")
    p.add_argument("--offline-jds", help="Directory of .txt JDs (skip live scraping)")
    p.add_argument("--posting-url", action="append", default=[],
                   help="Direct posting URL to scrape (repeatable)")
    p.add_argument("--out", default="output", help="Output directory")
    args = p.parse_args(argv)

    from .pipeline import run
    report = run(resume_path=args.resume, seed_jd_path=args.jd, city=args.city,
                 worked_example_path=args.worked_example, mode=args.mode,
                 offline_jds_dir=args.offline_jds,
                 posting_urls=args.posting_url or None, out_dir=args.out)
    print(f"ATS score: {report.ats_score}% after {report.iterations} iteration(s)")
    print(f"Changes: {len(report.changes)} "
          f"({sum(1 for c in report.changes if c.needs_review)} need review)")
    print(f"Outputs written to: {args.out}/")
    if report.ats_score < 90:
        print("WARNING: score below 90% — review change_report.md before sending.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
