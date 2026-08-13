"""Offline test suite for Parivartan AI (stdlib unittest — no pytest, no network)."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from parivartan import ats
from parivartan.aggregator import aggregate
from parivartan.models import JobPosting
from parivartan.resume_parser import parse_resume
from parivartan.rewrite import (HeuristicRewriter, load_worked_example,
                                load_worked_examples, select_examples,
                                realign_headline, validate_bullet, extract_facts,
                                allowed_surfaced_terms)
from parivartan.scraper import load_offline_jds

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"


def _profile():
    seed = JobPosting(title="Data Engineer (Databricks)", company="(seed)",
                      location="Austin, TX", url="seed://local",
                      description=(EXAMPLES / "seed_jd.txt").read_text())
    return aggregate(seed, load_offline_jds(EXAMPLES / "jds"))


class TestParser(unittest.TestCase):
    def test_parse_sample_resume(self):
        r = parse_resume(EXAMPLES / "sample_resume.txt")
        self.assertEqual(r.headline, "Embedded Systems Engineer")
        self.assertIn("Python", r.skills)
        self.assertEqual(len(r.experience), 2)
        self.assertEqual(r.experience[0].title, "Senior Embedded Engineer")
        self.assertEqual(r.experience[0].company, "Nexa Devices")
        self.assertTrue(any("35%" in b for b in r.experience[0].bullets))
        self.assertTrue(r.summary)
        self.assertTrue(r.education)

    def test_worked_example_rejects_placeholders(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            f.write('{"original_bullet": "[PASTE YOUR REAL BULLET HERE]", '
                    '"target_jd_line": "x", "ideal_rewrite": "y"}')
            path = f.name
        with self.assertRaises(ValueError):
            load_worked_example(path)

    def test_worked_example_loads(self):
        ex = load_worked_example(EXAMPLES / "worked_example.json")
        self.assertIn("firmware", ex["original_bullet"])

    def test_multi_example_set(self):
        examples = load_worked_examples(EXAMPLES / "worked_examples.json")
        self.assertGreaterEqual(len(examples), 4)
        families = {e["target_family"] for e in examples}
        self.assertIn("data/ai", families)
        self.assertIn("backend/api", families)
        picked = select_examples(examples, "Backend / API Developer")
        self.assertTrue(all(e.get("target_family") in ("backend/api", "generic")
                            for e in picked))

    def test_location_realignment_flagged(self):
        from parivartan.rewrite import realign_location
        r = parse_resume(EXAMPLES / "sample_resume.txt")
        changes = []
        realign_location(r, "Chicago, IL", dry_changes=changes)
        self.assertEqual(len(changes), 1)
        self.assertTrue(changes[0].needs_review)
        self.assertEqual(changes[0].kind, "location")
        self.assertIn("Chicago, IL", r.contact)
        # Same city is a no-op.
        changes2 = []
        realign_location(r, "Chicago, IL", dry_changes=changes2)
        self.assertEqual(changes2, [])


class TestAggregator(unittest.TestCase):
    def test_profile(self):
        p = _profile()
        self.assertIn("python", p.tools)
        self.assertIn("sql", p.tools)
        self.assertIn("databricks", p.tools)
        self.assertIn("airflow", p.tools)
        self.assertTrue(p.responsibilities)
        self.assertEqual(len(p.postings), 11)  # seed + 10 fixtures
        self.assertNotEqual(p.seniority, "unspecified")


class TestScoring(unittest.TestCase):
    def test_score_components_bounded(self):
        r = parse_resume(EXAMPLES / "sample_resume.txt")
        score, bd = ats.score(r, _profile())
        self.assertTrue(0 <= score <= 100)
        for k in ats.WEIGHTS:
            self.assertTrue(0 <= bd[k] <= 1, k)

    def test_headline_realigned_scores_higher(self):
        p = _profile()
        r1 = parse_resume(EXAMPLES / "sample_resume.txt")
        r2 = parse_resume(EXAMPLES / "sample_resume.txt")
        s1, _ = ats.score(r1, p)
        realign_headline(r2, p, "aggressive", dry_changes=[])
        s2, _ = ats.score(r2, p)
        self.assertGreater(s2, s1)


class TestRewriteEthics(unittest.TestCase):
    def test_validate_bullet_catches_invention(self):
        facts = extract_facts("Built pipelines in Python, cutting loss by 35% at Nexa Devices.")
        self.assertEqual(validate_bullet("Built pipelines in Python, cutting loss by 35%.", facts), [])
        invented = validate_bullet("Built Spark pipelines, cutting loss by 60% at Google.", facts)
        self.assertIn("60", invented)
        self.assertIn("google", invented)

    def test_heuristic_rewrite_preserves_facts(self):
        r = parse_resume(EXAMPLES / "sample_resume.txt")
        facts = extract_facts(r.raw_text)
        rw = HeuristicRewriter(mode="strict")
        p = _profile()
        for entry in r.experience:
            for b in entry.bullets:
                out = rw.rewrite_bullet(b, p, p.skills + p.tools, dry_changes=[])
                invented = validate_bullet(out, facts, allowed=allowed_surfaced_terms(b))
                self.assertEqual(invented, [], f"invented facts in: {out}")

    def test_title_change_flagged(self):
        r = parse_resume(EXAMPLES / "sample_resume.txt")
        changes = []
        realign_headline(r, _profile(), "aggressive", dry_changes=changes)
        self.assertEqual(len(changes), 1)
        self.assertTrue(changes[0].needs_review)
        self.assertEqual(changes[0].kind, "title")
        self.assertIn("Data Engineer", r.headline)

    def test_historical_titles_untouched(self):
        r = parse_resume(EXAMPLES / "sample_resume.txt")
        p = _profile()
        changes = []
        rw = HeuristicRewriter(mode="aggressive")
        realign_headline(r, p, "aggressive", dry_changes=changes)
        r, *_ = ats.iterate(r, p, rw, threshold=0, max_iters=1)
        self.assertEqual(r.experience[0].title, "Senior Embedded Engineer")
        self.assertEqual(r.experience[1].title, "Embedded Engineer")


class TestIterationLoop(unittest.TestCase):
    def test_loop_improves_or_holds_score(self):
        r = parse_resume(EXAMPLES / "sample_resume.txt")
        p = _profile()
        before, _ = ats.score(r, p)
        rw = HeuristicRewriter(mode="strict")
        r, after, bd, iters, changes = ats.iterate(r, p, rw)
        self.assertGreaterEqual(after, before)
        self.assertLessEqual(iters, ats.MAX_ITERS)


class TestIntake(unittest.TestCase):
    def _gaps_and_questions(self):
        from parivartan.intake import detect_gaps, generate_questions
        r = parse_resume(EXAMPLES / "sample_resume.txt")
        p = _profile()
        _, bd = ats.score(r, p)
        gaps = detect_gaps(r, p, bd)
        return r, gaps, generate_questions(gaps, r)

    def test_gap_detection_targets_missing_terms(self):
        from parivartan.intake import detect_gaps
        _, gaps, _ = self._gaps_and_questions()
        terms = {g.term for g in gaps}
        self.assertIn("databricks", terms)
        self.assertIn("airflow", terms)
        self.assertLessEqual(len(gaps), 7)

    def test_questions_are_specific_and_deduped(self):
        _, _, questions = self._gaps_and_questions()
        self.assertLessEqual(len(questions), 7)
        bodies = [q.text.replace(q.gap_skill, "") for q in questions]
        self.assertEqual(len(bodies), len(set(bodies)), "duplicate question bodies")

    def test_negative_answer_never_creates_bullet(self):
        from parivartan.intake import evaluate_answer
        _, _, questions = self._gaps_and_questions()
        rec = evaluate_answer(questions[0], "I only read about it, never used it.")
        self.assertEqual(rec["status"], "not_applicable")
        self.assertEqual(rec["new_bullet_draft"], "")

    def test_detailed_answer_adds_bullet_and_raises_score(self):
        from parivartan.intake import evaluate_answer, merge_bullet
        r, _, questions = self._gaps_and_questions()
        p = _profile()
        q = next(q for q in questions if "databricks" in q.gap_skill)
        answer = ("Yes — for a university project I built a Databricks notebook "
                  "pipeline with PySpark that cleaned and aggregated about 500,000 "
                  "rows of IoT telemetry into Delta tables, run weekly for 8 weeks.")
        rec = evaluate_answer(q, answer)
        self.assertEqual(rec["status"], "added")
        self.assertIn(rec["confidence"], ("high", "medium"))
        before, _ = ats.score(r, p)
        self.assertTrue(merge_bullet(r, rec))
        after, _ = ats.score(r, p)
        self.assertGreater(after, before)

    def test_vague_answer_asks_followup(self):
        from parivartan.intake import evaluate_answer
        _, _, questions = self._gaps_and_questions()
        rec = evaluate_answer(questions[0], "Yes, I used it for a project once.")
        self.assertEqual(rec["status"], "needs_more_detail")
        self.assertIn("FOLLOW-UP", rec["new_bullet_draft"])


class TestPipeline(unittest.TestCase):
    def test_end_to_end_offline(self):
        from parivartan.pipeline import run
        with tempfile.TemporaryDirectory() as tmp:
            report = run(
                resume_path=EXAMPLES / "sample_resume.txt",
                seed_jd_path=EXAMPLES / "seed_jd.txt",
                city="Austin, TX",
                worked_example_path=EXAMPLES / "worked_example.json",
                mode="strict",
                offline_jds_dir=EXAMPLES / "jds",
                out_dir=tmp)
            self.assertTrue((Path(tmp) / "tailored_resume.docx").exists())
            self.assertTrue((Path(tmp) / "change_report.md").exists())
            self.assertTrue((Path(tmp) / "intake_questions.json").exists())
            self.assertEqual(len(report.jds_used), 11)
            self.assertTrue(all(c.kind != "title" or c.needs_review
                                for c in report.changes))

    def test_pipeline_with_intake_answers(self):
        from parivartan.pipeline import run
        import json
        with tempfile.TemporaryDirectory() as tmp:
            # First pass: dump questions.
            run(resume_path=EXAMPLES / "sample_resume.txt",
                seed_jd_path=EXAMPLES / "seed_jd.txt", city="Austin, TX",
                worked_example_path=EXAMPLES / "worked_example.json",
                mode="strict", offline_jds_dir=EXAMPLES / "jds", out_dir=tmp)
            questions = json.loads(
                (Path(tmp) / "intake_questions.json").read_text())
            q = next(q for q in questions if "databricks" in q["gap_skill"])
            answers = {q["id"]: "Built a Databricks notebook pipeline with "
                                "PySpark over 500,000 telemetry rows into Delta "
                                "tables for a university project, run weekly."}
            report = run(resume_path=EXAMPLES / "sample_resume.txt",
                         seed_jd_path=EXAMPLES / "seed_jd.txt", city="Austin, TX",
                         worked_example_path=EXAMPLES / "worked_example.json",
                         mode="strict", offline_jds_dir=EXAMPLES / "jds",
                         intake_answers=answers, out_dir=tmp)
            self.assertIsNotNone(report.initial_ats_score)
            self.assertGreater(report.ats_score, report.initial_ats_score)
            self.assertEqual(len(report.intake_records), 1)
            self.assertTrue(any(c.kind == "intake" and c.needs_review
                                for c in report.changes))


if __name__ == "__main__":
    unittest.main()
