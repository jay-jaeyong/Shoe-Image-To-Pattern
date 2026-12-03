"""실험 4(v2_template) 판정 화면, 보정, 집계 테스트 (R59, R60)."""

import json
import re
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts.experiments.direct_color_pattern import aggregate, make_judging

LAYOUT = make_judging.LAYOUTS["v2_template"]
CONDS = ("mirror_top", "v2_top")
TEMPLATE_CONDS = ("current_notop", "current_top", "open_notop", "open_top")
ZONES = (
    "vamp가 한 장으로 이어진다", "lace cage 모양이 실물과 같다",
    "발목 입구~아일릿 스테이 사이를 원단으로 메우지 않았다", "tongue를 그리지 않았다",
    "신발끈을 그리지 않았다", "실물에 없는 패널·모양이 없다", "틀의 선·글자가 남지 않았다",
    "좌우 배치가 맞다", "평면 패턴이다", "배경이 흰색이다",
)
TOE = ("토캡 안에서 갈라짐", "토캡이 갈라지지 않음", "vamp까지 갈라짐", "아일릿 스테이(Eyestay)까지 갈라짐")


def write_png(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (40, 60)).save(path)


def judged(wrong=(), toe=TOE[0], heel="양쪽에 온전히 중복", accuracy="보통"):
    """wrong에 든 구역만 틀림, 나머지는 맞음."""
    return {"zones": {z: ("틀림" if z in wrong else "맞음") for z in ZONES},
            "toe_cut": toe, "heel": heel, "pattern_accuracy": accuracy, "reason": None}


class LayoutTest(unittest.TestCase):
    def test_layout_matches_r59(self):
        self.assertEqual(LAYOUT.conditions, CONDS)
        self.assertEqual((LAYOUT.runs, len(LAYOUT.shoes)), (2, 8))
        self.assertEqual(LAYOUT.zones, ZONES)
        self.assertEqual(LAYOUT.toe_choices, TOE)
        self.assertEqual(LAYOUT.heel_choices, make_judging.TEMPLATE_HEEL_CHOICES)
        self.assertFalse(LAYOUT.use_features)
        self.assertTrue(LAYOUT.pick_best)


class PageAndCalibrationTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.results = self.tmp / "v2_template"
        for c in CONDS:
            for n in (1, 2):
                write_png(self.results / c / "s1" / f"run_{n}.png")
        # 실험 3 판정 결과: 신발 8종 × 4조건 × 2회, 정확도만 있으면 후보다.
        self.exp3 = self.tmp / "template_top"
        key, judgments = {}, {}
        self.shoes = tuple(f"s{i}" for i in range(1, 9))
        for shoe in self.shoes:
            for c in TEMPLATE_CONDS:
                for n in (1, 2):
                    image_id = f"{shoe}{c}{n}"
                    key[image_id] = {"condition": c, "shoe": shoe, "run": n}
                    write_png(self.exp3 / c / shoe / f"run_{n}.png")
                    judgments[image_id] = {"zones": {}, "heel": None, "pattern_accuracy": "좋음", "reason": None}
        key["old_cal"] = {"condition": "calibration", "shoe": "s1", "run": None, "calibration": {}}
        (self.exp3 / "judging").mkdir()
        (self.exp3 / "judging" / "key.json").write_text(json.dumps(key), encoding="utf-8")
        (self.exp3 / "judging" / "judgments_all.json").write_text(
            json.dumps({"shoe": "all", "judgments": judgments}), encoding="utf-8")

    def test_calibration_takes_ten_judged_experiment_3_images(self):
        picked = make_judging.pick_calibration(self.exp3, self.shoes, count=10, seed=2,
                                               conditions=TEMPLATE_CONDS, require=("pattern_accuracy",))
        self.assertEqual(len(picked), 10)
        self.assertEqual(sorted({p["shoe"] for p in picked}), list(self.shoes))
        self.assertTrue(all(p["condition"] in TEMPLATE_CONDS for p in picked))   # 실험 3의 보정 장은 빼고
        self.assertTrue(all(p["pattern_accuracy"] == "좋음" for p in picked))

    def test_page_has_r59_items_and_no_condition_names(self):
        calibration = make_judging.pick_calibration(self.exp3, ("s1",), count=1, seed=2,
                                                    conditions=TEMPLATE_CONDS, require=("pattern_accuracy",))
        (page,), key_path = make_judging.build({"s1": []}, self.results, self.results / "judging", seed=4,
                                               layout=LAYOUT, calibration=calibration)
        html = page.read_text(encoding="utf-8")
        for hidden in CONDS + TEMPLATE_CONDS + ("calibration", "template_top", "v2_template"):
            self.assertNotIn(hidden, html)
        for text in ZONES + TOE + LAYOUT.heel_choices + ("가장 나은 한 장", "패턴 정확도", "평가 이유"):
            self.assertIn(text, html)
        self.assertEqual(len(re.findall(r'<img src="', html)), 4 + 1)
        # 장마다 구역 10 × 2 + 앞코 4 + 뒤축 5 + 정확도 3 + 가장 나은 한 장 1
        self.assertEqual(html.count('type="radio"'), 5 * (20 + 4 + 5 + 3 + 1))
        key = json.loads(key_path.read_text(encoding="utf-8"))
        self.assertEqual(sum(1 for v in key.values() if v["condition"] == "calibration"), 1)


class V2AggregateTest(unittest.TestCase):
    SHOES = tuple(f"shoe_{i}" for i in range(8))

    def _key_and_docs(self, mirror, v2):
        """mirror·v2: 신발 번호 → 그 신발 두 장의 판정."""
        key, judgments = {}, {}
        for condition, table in (("mirror_top", mirror), ("v2_top", v2)):
            for i, shoe in enumerate(self.SHOES):
                for n in (1, 2):
                    image_id = f"{condition}{i}{n}"
                    key[image_id] = {"condition": condition, "shoe": shoe, "run": n}
                    judgments[image_id] = table(i)
        return key, [{"shoe": "all", "best": None, "judgments": judgments}]

    def test_image_pass_needs_toe_heel_vamp_tongue_and_laces(self):
        self.assertTrue(aggregate.v2_image_passes(judged()))
        self.assertTrue(aggregate.v2_image_passes(judged(heel="절반씩 나뉨", wrong=("배경이 흰색이다",))))
        for failing in (judged(toe=TOE[1]), judged(heel="틀을 벗어남"), judged(wrong=(ZONES[0],)),
                        judged(wrong=(ZONES[3],)), judged(wrong=(ZONES[4],)), {}):
            self.assertFalse(aggregate.v2_image_passes(failing))

    def test_table_has_a_pass_column(self):
        key, docs = self._key_and_docs(lambda i: judged(), lambda i: judged(toe=TOE[2]))
        features = {s: [] for s in self.SHOES}
        table = aggregate.to_markdown(aggregate.count(docs, key, features, LAYOUT), key, features, LAYOUT)
        header = table.splitlines()[0]
        self.assertTrue(header.rstrip(" |").endswith("장별 합격"))
        self.assertTrue(any(line.startswith("| shoe_0 | mirror_top |") and line.endswith("| 2 |")
                            for line in table.splitlines()))
        self.assertTrue(any(line.startswith("| shoe_0 | v2_top |") and line.endswith("| 0 |")
                            for line in table.splitlines()))

    def test_v2_is_adopted_when_extra_panels_drop_in_five_shoes_without_losing_passes(self):
        panel = ZONES[5]
        key, docs = self._key_and_docs(lambda i: judged(wrong=(panel,)),
                                       lambda i: judged() if i < 5 else judged(wrong=(panel,)))
        verdict = aggregate.v2_verdict(docs, key)
        self.assertEqual((verdict["panel_better_shoes"], verdict["pass"]), (5, {"mirror_top": 16, "v2_top": 16}))
        self.assertEqual(verdict["decision"], "채택")
        self.assertIn("채택", aggregate.v2_verdict_markdown(verdict))

    def test_losing_four_passes_blocks_adoption(self):
        panel = ZONES[5]
        key, docs = self._key_and_docs(
            lambda i: judged(wrong=(panel,)),
            lambda i: judged(toe=TOE[1]) if i < 2 else judged())
        verdict = aggregate.v2_verdict(docs, key)
        self.assertEqual(verdict["panel_better_shoes"], 8)
        self.assertEqual(verdict["pass"], {"mirror_top": 16, "v2_top": 12})
        self.assertEqual(verdict["decision"], "미채택")

    def test_three_more_frame_artefacts_reject_v2(self):
        artefact = ZONES[6]   # 틀의 선·글자가 남지 않았다
        key, docs = self._key_and_docs(
            lambda i: judged(wrong=(ZONES[5],)),
            lambda i: judged(wrong=(artefact,)) if i < 2 else judged())
        verdict = aggregate.v2_verdict(docs, key)
        self.assertEqual(verdict["reject_counts"][artefact], {"mirror_top": 0, "v2_top": 4})
        self.assertEqual(verdict["decision"], "기각")

    def test_calibration_compares_pattern_accuracy_only(self):
        key = {"c1": {"condition": "calibration", "shoe": "s", "run": None,
                      "calibration": {"pattern_accuracy": "보통", "heel": None, "condition": "open_top", "run": 1,
                                      "id": "x"}}}
        doc = {"shoe": "s", "best": None, "judgments": {"c1": judged(heel="틀을 벗어남", accuracy="보통")}}
        report = aggregate.calibration_report([doc], key, compare_heel=False)
        self.assertEqual((report["judged"], report["changed"], report["heel_changed"]), (1, 0, 0))


if __name__ == "__main__":
    unittest.main()
