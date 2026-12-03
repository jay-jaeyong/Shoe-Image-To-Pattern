"""배경 정리 검증 스크립트 테스트 (R11). 실제 실험 출력 대신 작은 합성 실험 폴더를 쓴다."""

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from scripts.experiments.direct_color_pattern import validate_cleanup


def pattern(with_label: bool) -> Image.Image:
    im = Image.new("RGB", (400, 600), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    draw.rectangle((100, 150, 300, 450), fill=(40, 80, 200))
    if with_label:
        draw.rectangle((20, 20, 34, 40), fill=(0, 0, 0))
        draw.rectangle((44, 20, 58, 40), fill=(0, 0, 0))
    return im


def frame() -> Image.Image:
    im = Image.new("RGB", (400, 600), (255, 255, 255))
    ImageDraw.Draw(im).rectangle((100, 150, 300, 450), outline=(0, 0, 0), width=3)
    return im


class ValidateCleanupTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.exp = self.tmp / "toe_label"
        for condition, run, label in (("v2_base", 1, True), ("v2_base", 2, False)):
            folder = self.exp / condition / "shoe_a"
            folder.mkdir(parents=True, exist_ok=True)
            pattern(label).save(folder / f"run_{run}.png")
        self.guides = {"v2_base": self.tmp / "frame.png"}
        frame().save(self.guides["v2_base"])
        self.write_runs({1: "ok", 2: "ok"})
        self.corpus = validate_cleanup.Corpus(self.exp, ("v2_base",), ("shoe_a",), 2, 2)
        judging = self.exp / "judging"
        judging.mkdir()
        (judging / "key.json").write_text(json.dumps({
            "aa": {"condition": "v2_base", "shoe": "shoe_a", "run": 1},
            "bb": {"condition": "v2_base", "shoe": "shoe_a", "run": 2},
            "cc": {"condition": "calibration", "shoe": "shoe_a", "run": None},
        }), encoding="utf-8")
        (judging / "judgments_shoe_a.json").write_text(json.dumps({"shoe": "shoe_a", "judgments": {
            "aa": {"zones": {validate_cleanup.RESIDUE_ZONE: "틀림"}},
            "bb": {"zones": {validate_cleanup.RESIDUE_ZONE: "맞음"}},
            "cc": {"zones": {validate_cleanup.RESIDUE_ZONE: "틀림"}},
        }}, ensure_ascii=False), encoding="utf-8")

    def write_runs(self, statuses: dict[int, str], guide_hash: str | None = None) -> None:
        import hashlib
        if guide_hash is None:
            guide_hash = hashlib.sha256((self.tmp / "frame.png").read_bytes()).hexdigest()
        rows = [{"condition": "v2_base", "shoe": "shoe_a", "run": n, "status": status,
                 "input_hashes": {"guide": guide_hash}} for n, status in statuses.items()]
        (self.exp / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    def validate(self):
        return validate_cleanup.validate([self.corpus], self.tmp / "out", self.guides)

    def test_rows_join_the_verdict_with_what_was_removed_and_write_comparisons(self):
        rows = self.validate()
        by_run = {row["run"]: row for row in rows}
        self.assertEqual(set(by_run), {1, 2})
        self.assertEqual((by_run[1]["verdict"], by_run[1]["removed"]), ("틀림", 2))
        self.assertEqual(by_run[1]["groups"], [(20, 20, 59, 41)])   # 가까운 두 글자는 한 자리
        self.assertEqual((by_run[2]["verdict"], by_run[2]["removed"], by_run[2]["compare"]), ("맞음", 0, None))
        compare = by_run[1]["compare"]
        self.assertEqual(compare, self.tmp / "out" / "toe_label" / "v2_base" / "shoe_a" / "run_1.png")
        self.assertEqual(Image.open(compare).size, ((400 * 2 + 24) // 2, 300))
        self.assertIn("| toe_label | v2_base | shoe_a | 1 | 틀림(잔류) | 2 |", validate_cleanup.table(rows))

    def test_overlapping_judgment_exports_are_rejected(self):
        (self.exp / "judging" / "judgments_copy.json").write_text(
            (self.exp / "judging" / "judgments_shoe_a.json").read_text(encoding="utf-8"), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.validate()

    def test_exports_without_a_key_fail_clearly(self):
        (self.exp / "judging" / "key.json").unlink()
        with self.assertRaises(FileNotFoundError) as ctx:
            self.validate()
        self.assertIn("key.json", str(ctx.exception))

    def test_a_corpus_of_the_wrong_size_is_reported_with_expected_and_actual_counts(self):
        self.assertEqual(validate_cleanup.corpus_problems([self.corpus]), [])
        wrong = validate_cleanup.Corpus(self.exp, ("v2_base",), ("shoe_a",), 2, 30)
        problems = validate_cleanup.corpus_problems([wrong])
        self.assertTrue(any("30" in p and "2" in p for p in problems), problems)

    def test_only_canonical_files_of_expected_conditions_are_counted(self):
        extra = [self.exp / "v2_base" / "shoe_a" / "run_1_copy.png", self.exp / "v2_base" / "shoe_a" / "run_3.png",
                 self.exp / "other" / "shoe_a" / "run_1.png", self.exp / "v2_base" / "shoe_b" / "run_1.png"]
        for path in extra:
            path.parent.mkdir(parents=True, exist_ok=True)
            pattern(False).save(path)
        self.assertEqual(validate_cleanup.corpus_problems([self.corpus]), [])
        self.assertEqual({row["run"] for row in self.validate()}, {1, 2})

    def test_run_identities_must_match_the_successful_runs_not_just_the_total(self):
        self.write_runs({1: "ok", 2: "no_image", 3: "ok"})
        corpus = validate_cleanup.Corpus(self.exp, ("v2_base",), ("shoe_a",), 3, 2)
        problems = validate_cleanup.corpus_problems([corpus])
        self.assertEqual(len(problems), 1)
        self.assertIn("run 2", problems[0])
        self.assertIn("run 3", problems[0])

    def test_a_guide_that_differs_from_the_one_recorded_for_the_run_is_named(self):
        self.assertEqual(validate_cleanup.guide_problems([self.corpus], self.guides), [])
        self.write_runs({1: "ok", 2: "ok"}, guide_hash="0" * 64)
        problems = validate_cleanup.guide_problems([self.corpus], self.guides)
        self.assertEqual(len(problems), 1)
        self.assertIn("v2_base", problems[0])
        self.assertIn(str(self.guides["v2_base"]), problems[0])
        self.assertIn("run 1", problems[0])

    def test_main_fails_when_the_guide_hash_does_not_match(self):
        import contextlib
        import io
        from unittest.mock import patch
        self.write_runs({1: "ok", 2: "ok"}, guide_hash="0" * 64)
        buf = io.StringIO()
        with patch.object(validate_cleanup, "CORPORA", (self.corpus,)), \
             patch.object(validate_cleanup, "GUIDES", self.guides), \
             patch.object(validate_cleanup, "OUT_DIR", self.tmp / "out"), \
             contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            self.assertNotEqual(validate_cleanup.main(), 0)
        self.assertIn(str(self.guides["v2_base"]), buf.getvalue())
        self.assertFalse((self.tmp / "out").exists())

    def test_main_fails_when_the_corpus_is_incomplete(self):
        import contextlib
        import io
        from unittest.mock import patch
        buf = io.StringIO()
        wrong = validate_cleanup.Corpus(self.exp, ("v2_base",), ("shoe_a",), 2, 30)
        with patch.object(validate_cleanup, "CORPORA", (wrong,)), \
             contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            self.assertNotEqual(validate_cleanup.main(), 0)
        self.assertIn("30", buf.getvalue())

    def test_main_fails_clearly_when_the_key_is_missing(self):
        import contextlib
        import io
        from unittest.mock import patch
        (self.exp / "judging" / "key.json").unlink()
        buf = io.StringIO()
        with patch.object(validate_cleanup, "CORPORA", (self.corpus,)), \
             patch.object(validate_cleanup, "GUIDES", self.guides), \
             patch.object(validate_cleanup, "OUT_DIR", self.tmp / "out"), \
             contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            self.assertNotEqual(validate_cleanup.main(), 0)
        self.assertIn("key.json", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
