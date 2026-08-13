"""Audit: how much of each target variant is traceable to the base resume?

Implements the spec's acceptance criterion "every rewritten bullet must trace
to a real fact in the original resume" as a measurable audit over the three
ground-truth PDFs. Run: python examples/audit_variants.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from parivartan.rewrite import extract_facts

INPUTS = Path(__file__).resolve().parent.parent / "inputs"
BASE = (INPUTS / "base_text.txt").read_text(encoding="utf-8", errors="replace")
VARIANTS = {
    "Variant A (AI Engineer)": INPUTS / "variant_a_text.txt",
    "Variant B (Analyst/Developer)": INPUTS / "variant_b_text.txt",
}


def skills_block(text: str) -> str:
    m = re.search(r"TECHNICAL SKILLS(.*?)(PROFESSIONAL EXPERIENCE|$)", text,
                  re.S | re.I)
    return m.group(1) if m else ""


def main() -> None:
    base_facts = extract_facts(BASE)
    base_tokens = set(re.findall(r"[a-z][a-z0-9/+.-]{2,}", BASE.lower()))

    for name, path in VARIANTS.items():
        text = path.read_text(encoding="utf-8", errors="replace")
        facts = extract_facts(text)
        untraceable_facts = sorted(f for f in facts - base_facts if len(f) > 2)

        skill_tokens = set(re.findall(r"[a-z][a-z0-9/+.-]{2,}",
                                      skills_block(text).lower()))
        skill_tokens -= {"and", "the", "for", "with", "concepts", "transferable"}
        traceable = {t for t in skill_tokens if t in base_tokens}
        pct = 100 * len(traceable) / max(len(skill_tokens), 1)

        print(f"\n=== {name} ===")
        print(f"skills vocabulary traceable to base: {len(traceable)}/{len(skill_tokens)} ({pct:.0f}%)")
        print(f"untraceable capitalized entities/numbers: {len(untraceable_facts)}")
        print("sample:", ", ".join(untraceable_facts[:25]))


if __name__ == "__main__":
    main()
