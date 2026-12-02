"""실험 5(toe_label) 판정 화면, 보정, 집계 테스트 (R67, R68)."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from scripts.experiments.direct_color_pattern import aggregate, make_judging

LAYOUT = make_judging.LAYOUTS["toe_label"]
CONDS = ("v2_base", "v2_toelabel")
ZONES = make_judging.LAYOUTS["v2_template"].zones
TOE = make_judging.LAYOUTS["v2_template"].toe_choices
ARTEFACT = "틀의 선·글자가 남지 않았다"
SHOES = tuple(f"shoe_{i}" for i in range(8))


def judged(toe=TOE[0], wrong=()):
    """나머지는 장별 합격이 되는 판정."""
    return {"zones": {z: ("틀림" if z in wrong else "맞음") for z in ZONES},
            "toe_cut": toe, "heel": "절반씩 나뉨", "pattern_accuracy": "보통", "reason": None}


def key_and_docs(base, toelabel):
    """base·toelabel: (신발 번호, 회차) → 판정."""
    key, judgments = {}, {}
    for condition, table in (("v2_base", base), ("v2_toelabel", toelabel)):
        for i, shoe in enumerate(SHOES):
            for n in (1, 2):
                image_id = f"{condition}{i}{n}"
                key[image_id] = {"condition": condition, "shoe": shoe, "run": n}
                judgments[image_id] = table(i, n)
    return key, [{"shoe": "all", "best": None, "judgments": judgments}]


class LayoutAndPageTest(unittest.TestCase):
    def test_layout_has_the_same_items_as_experiment_4(self):
        v2 = make_judging.LAYOUTS["v2_template"]
        self.assertEqual(LAYOUT.out_dir, Path("outputs/experiments/toe_label"))
        self.assertEqual(LAYOUT.conditions, CONDS)
        self.assertEqual((LAYOUT.zones, LAYOUT.toe_choices, LAYOUT.heel_choices), (v2.zones, v2.toe_choices, v2.heel_choices))
        self.assertEqual((LAYOUT.runs, LAYOUT.shoes), (2, v2.shoes))
        self.assertEqual((LAYOUT.use_features, LAYOUT.pick_best, LAYOUT.count_passes), (False, True, True))

    def test_page_has_no_condition_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            results = Path(tmp)
            for c in CONDS:
                for n in (1, 2):
                    (results / c / "s1").mkdir(parents=True, exist_ok=True)
                    Image.new("RGB", (40, 60)).save(results / c / "s1" / f"run_{n}.png")
            (page,), _ = make_judging.build({"s1": []}, results, results / "judging", seed=1, layout=LAYOUT)
            html = page.read_text(encoding="utf-8")
        for hidden in CONDS + ("toe_label", "toelabel", "calibration", "v2_template", "mirror_top", "v2_top"):
            self.assertNotIn(hidden, html)
        self.assertEqual(html.count("<img src="), 4)

    def test_calibration_comes_from_judged_experiment_4_images(self):
        calls = {}

        def fake_pick(source_dir, shoes, **kwargs):
            calls.update(source=source_dir, shoes=shoes, **kwargs)
            return []

        def fake_build(features, results_dir, out_dir, **kwargs):
            calls.update(results=results_dir, layout=kwargs["layout"])
            return [], out_dir / "key.json"

        with patch.object(make_judging, "pick_calibration", fake_pick), \
             patch.object(make_judging, "build", fake_build), contextlib.redirect_stdout(io.StringIO()):
            make_judging.main(["--experiment", "toe_label"])
        self.assertEqual(calls["source"], Path("outputs/experiments/v2_template"))
        self.assertEqual((calls["count"], calls["conditions"], calls["require"]),
                         (10, ("mirror_top", "v2_top"), ("pattern_accuracy",)))
        self.assertEqual((calls["results"], calls["layout"]), (LAYOUT.out_dir, LAYOUT))


class ToeVerdictTest(unittest.TestCase):
    def test_three_more_toe_passes_spread_over_more_shoes_is_adopted(self):
        # 대조군은 신발마다 한 장만 토캡 합격. 라벨 틀은 0·1·2번 신발에서 두 장 다 합격(+3).
        key, docs = key_and_docs(lambda i, n: judged() if n == 1 else judged(toe=TOE[2]),
                                 lambda i, n: judged() if n == 1 or i < 3 else judged(toe=TOE[2]))
        verdict = aggregate.toe_verdict(docs, key)
        self.assertEqual(verdict["toe_pass"], {"v2_base": 8, "v2_toelabel": 11})
        self.assertEqual((verdict["improved_shoes"], verdict["worse_shoes"]), (3, 0))
        self.assertEqual(verdict["decision"], "채택")

    def test_three_more_toe_passes_from_as_many_better_as_worse_shoes_is_not_adopted(self):
        # 토캡 합격 장 수(신발별): 대조군 0·1·2번 0장, 3·4·5번 2장, 6·7번 1장 = 8장
        #                       라벨 틀 0·1·2번 2장, 3·4·5번 1장, 6·7번 1장 = 11장 → +3이지만 3종 대 3종
        def table(counts):
            return lambda i, n: judged() if n <= counts[i] else judged(toe=TOE[1])

        key, docs = key_and_docs(table((0, 0, 0, 2, 2, 2, 1, 1)), table((2, 2, 2, 1, 1, 1, 1, 1)))
        verdict = aggregate.toe_verdict(docs, key)
        self.assertEqual(verdict["toe_pass"], {"v2_base": 8, "v2_toelabel": 11})
        self.assertEqual((verdict["improved_shoes"], verdict["worse_shoes"]), (3, 3))
        self.assertEqual(verdict["decision"], "미채택")

    def test_two_more_frame_artefacts_reject(self):
        key, docs = key_and_docs(lambda i, n: judged(toe=TOE[1]),
                                 lambda i, n: judged(wrong=(ARTEFACT,)) if i == 0 else judged())
        verdict = aggregate.toe_verdict(docs, key)
        self.assertEqual(verdict["artefact"], {"v2_base": 0, "v2_toelabel": 2})
        self.assertEqual(verdict["decision"], "기각")

    def test_losing_three_image_passes_rejects(self):
        key, docs = key_and_docs(lambda i, n: judged(),
                                 lambda i, n: judged(wrong=(ZONES[0],)) if (i, n) in ((0, 1), (0, 2), (1, 1)) else judged())
        verdict = aggregate.toe_verdict(docs, key)
        self.assertEqual(verdict["pass"], {"v2_base": 16, "v2_toelabel": 13})
        self.assertEqual(verdict["decision"], "기각")


class MaxTokensReportTest(unittest.TestCase):
    def test_counts_attempts_cut_by_max_tokens_near_the_16384_limit(self):
        def attempt(reason, output, thoughts):
            return {"finish_reason": reason, "images": 0, "text": "",
                    "usage": {"output_tokens": output, "thoughts_tokens": thoughts}, "seconds": 1.0}

        rows = [
            {"condition": "v2_base", "shoe": "a", "run": 1,
             "attempts": [attempt("MAX_TOKENS", 1200, 15100), attempt("STOP", 1120, 3000)]},
            {"condition": "v2_toelabel", "shoe": "b", "run": 2,
             "attempts": [attempt("MAX_TOKENS", 300, 2000)]},
            {"condition": "v2_toelabel", "shoe": "c", "run": 1, "attempts": [attempt("STOP", 1120, 9000)]},
        ]
        report = aggregate.max_tokens_report(rows)
        self.assertEqual((report["attempts"], report["max_tokens"], report["near_limit"]), (4, 2, 1))
        text = aggregate.toe_verdict_markdown(aggregate.toe_verdict([], {}), report)
        self.assertIn("MAX_TOKENS로 끝난 시도: 2회", text)
        self.assertIn("한도(16384) 근처까지 쓴 것: 1회", text)


if __name__ == "__main__":
    unittest.main()
