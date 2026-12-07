"""실험 3(template_top) 판정 화면, 보정 이미지, 집계 테스트 (R49–R51)."""

import json
import re
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts.experiments.direct_color_pattern import aggregate, make_judging

LAYOUT = make_judging.LAYOUTS["template_top"]
CONDS = ("current_notop", "current_top", "open_notop", "open_top")
EXP2_CONDS = ("control", "heel_strict", "toe_stop")
EXP2_SHOES = ("s1", "s2", "s3", "s4", "s5")
ZONES = make_judging.ZONES
GOOD = "절반씩 나뉨"


def write_png(path: Path, color=(0, 0, 0)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (40, 60), color).save(path)


def make_exp2(root: Path, unjudged=()):
    """실험 2 결과·대응표·판정 파일. unjudged에 든 (신발, 조건)은 판정이 비어 있다."""
    key, by_shoe = {}, {}
    for shoe in EXP2_SHOES:
        for c in EXP2_CONDS:
            for n in range(1, 5):
                image_id = f"{shoe}{c[:2]}{n}"
                key[image_id] = {"condition": c, "shoe": shoe, "run": n}
                write_png(root / c / shoe / f"run_{n}.png", (n, 0, 0))
                judged = (shoe, c) not in unjudged
                by_shoe.setdefault(shoe, {})[image_id] = {
                    "features": {}, "heel": "양쪽에 온전히 중복" if judged else None, "toe_cut": None,
                    "pattern_accuracy": "보통" if judged else None, "reason": None}
    (root / "judging").mkdir(parents=True)
    (root / "judging" / "key.json").write_text(json.dumps(key), encoding="utf-8")
    for shoe, judgments in by_shoe.items():
        (root / "judging" / f"judgments_{shoe}.json").write_text(
            json.dumps({"shoe": shoe, "judgments": judgments}, ensure_ascii=False), encoding="utf-8")


class LayoutTest(unittest.TestCase):
    def test_layout_matches_r49(self):
        self.assertEqual(LAYOUT.conditions, CONDS)
        self.assertEqual(LAYOUT.runs, 2)
        self.assertEqual(len(LAYOUT.shoes), 8)
        self.assertEqual(LAYOUT.heel_choices,
                         ("절반씩 나뉨", "양쪽에 온전히 중복", "가운데가 양쪽 다 빠짐", "틈이 닫히거나 이어짐", "틀을 벗어남"))
        self.assertEqual(LAYOUT.zones, (
            "끈구멍 줄(lace cage) 모양이 실물과 같다", "발등(vamp)이 한 장으로 이어진다",
            "앞코 절개가 토캡 안에서 끝난다", "목(throat) 자리를 원단으로 메우지 않았다",
            "위에서 내려다본 신발 그림이 아니라 평면 패턴이다", "배경이 흰색이다"))
        self.assertFalse(LAYOUT.use_features)
        # 보정용으로 실험 2의 뒤축 선택지를 전부 실험 3 선택지로 옮길 수 있다.
        exp2 = make_judging.LAYOUTS["heel_toe"].heel_choices
        self.assertEqual(set(make_judging.HEEL_TOE_TO_TEMPLATE_HEEL), set(exp2))
        self.assertLessEqual(set(make_judging.HEEL_TOE_TO_TEMPLATE_HEEL.values()), set(LAYOUT.heel_choices))
        self.assertTrue(LAYOUT.pick_best)


class CalibrationPickTest(unittest.TestCase):
    def test_ten_judged_images_spread_over_shoes_and_conditions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "exp2"
            make_exp2(root, unjudged={("s1", "control")})
            picked = make_judging.pick_calibration(root, EXP2_SHOES, count=10, seed=1)
            self.assertTrue(all(p["image"].exists() for p in picked))
        self.assertEqual(len(picked), 10)
        self.assertEqual(sorted(p["shoe"] for p in picked), sorted(EXP2_SHOES * 2))
        conditions = sorted(p["condition"] for p in picked)
        self.assertEqual(sorted(conditions.count(c) for c in EXP2_CONDS), [3, 3, 4])
        self.assertNotIn(("s1", "control"), {(p["shoe"], p["condition"]) for p in picked})
        for p in picked:
            # 실험 2 뒤축 선택지는 실험 3 이름으로 옮겨 둔다.
            self.assertEqual((p["pattern_accuracy"], p["heel"]), ("보통", "양쪽에 온전히 중복"))


class TemplateJudgingPageTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.results = self.tmp / "template_top"
        for c in CONDS:
            for shoe in ("s1", "new_shoe"):
                for n in (1, 2):
                    write_png(self.results / c / shoe / f"run_{n}.png")
        self.exp2 = self.tmp / "exp2"
        make_exp2(self.exp2)
        self.features = {"s1": [], "new_shoe": []}

    def _build(self):
        calibration = make_judging.pick_calibration(self.exp2, ("s1",), count=2, seed=3)
        return make_judging.build(self.features, self.results, self.results / "judging", seed=5,
                                  layout=LAYOUT, calibration=calibration)

    def test_pages_carry_r49_items_and_hide_conditions_and_calibration(self):
        pages, key_path = self._build()
        by_shoe = {p.parent.name: p.read_text(encoding="utf-8") for p in pages}
        for html in by_shoe.values():
            for hidden in CONDS + EXP2_CONDS + ("calibration", "보정", "exp2"):
                self.assertNotIn(hidden, html)
            for text in ZONES + LAYOUT.heel_choices + ("맞음", "틀림", "가장 나은 한 장", "패턴 정확도", "평가 이유"):
                self.assertIn(text, html)
            self.assertIn('id="zoom"', html)
            self.assertNotIn("앞코 절개</legend>", html)
        self.assertEqual(len(re.findall(r'<img src="', by_shoe["s1"])), 8 + 2)   # 보정 2장이 섞인다
        self.assertEqual(len(re.findall(r'<img src="', by_shoe["new_shoe"])), 8)
        # 장마다 구역 6 × 2 + 뒤축 5 + 정확도 3 + 가장 나은 한 장 1
        self.assertEqual(by_shoe["new_shoe"].count('type="radio"'), 8 * (12 + 5 + 3 + 1))
        key = json.loads(key_path.read_text(encoding="utf-8"))
        calibration = [v for v in key.values() if v.get("calibration")]
        self.assertEqual(len(calibration), 2)
        self.assertTrue(all(v["shoe"] == "s1" and v["condition"] == "calibration" for v in calibration))
        self.assertEqual(calibration[0]["calibration"]["pattern_accuracy"], "보통")


def zones(*answers):
    return dict(zip(ZONES, answers))


def judged(score_zones, heel=GOOD, accuracy="보통"):
    """앞 score_zones개 구역만 맞음, 나머지는 틀림."""
    return {"zones": zones(*(["맞음"] * score_zones + ["틀림"] * (6 - score_zones))),
            "heel": heel, "pattern_accuracy": accuracy, "reason": None}


class TemplateAggregateTest(unittest.TestCase):
    SHOES = tuple(f"shoe_{i}" for i in range(8))

    def _key_and_doc(self, open_bonus):
        """open 틀이 신발마다 open_bonus[i]만큼 구역을 더 맞힌다. top은 효과 없음."""
        key, judgments = {}, {}
        for i, shoe in enumerate(self.SHOES):
            for c in CONDS:
                for n in (1, 2):
                    image_id = f"{i}{c}{n}"
                    key[image_id] = {"condition": c, "shoe": shoe, "run": n}
                    judgments[image_id] = judged(3 + (open_bonus[i] if c.startswith("open") else 0))
        return key, [{"shoe": "all", "best": None, "judgments": judgments}]

    def test_table_counts_zones_heel_accuracy_and_best(self):
        key = {"a": {"condition": "current_top", "shoe": "s1", "run": 1},
               "b": {"condition": "current_top", "shoe": "s1", "run": 2}}
        doc = {"shoe": "s1", "best": "a", "judgments": {"a": judged(2, accuracy="좋음")}}
        features = {"s1": []}
        counts = aggregate.count([doc], key, features, layout=LAYOUT)
        bucket = counts[("s1", "current_top")]
        self.assertEqual((bucket["①맞음"], bucket["②맞음"], bucket["③틀림"]), (1, 1, 1))
        self.assertEqual((bucket[GOOD], bucket["좋음"], bucket["가장 나음"], bucket["판정"]), (1, 1, 1, 1))
        self.assertEqual((bucket["구역 미판정"], bucket["뒤축 미판정"], bucket["정확도 미판정"]), (6, 1, 1))
        table = aggregate.to_markdown(counts, key, features, layout=LAYOUT)
        self.assertIn("| s1 | current_top | 2 | 2 | 1 |", table)
        self.assertIn("| s1 | open_top | 2 | 0 | 0 |", table)

    def test_factor_table_applies_r51(self):
        key, docs = self._key_and_doc(open_bonus=[1, 1, 1, 1, 1, 1, 0, -1])
        factors = aggregate.factor_effects(docs, key, LAYOUT)
        template = {row["split"]: row for row in factors["틀"]}
        self.assertEqual(set(template), {"notop", "top"})
        for row in template.values():
            self.assertEqual((row["improved"], row["same"], row["worse"]), (6, 1, 1))
            self.assertEqual(row["score_diff"], 2 * 5)          # 장마다 차이의 합
            self.assertEqual(row["regressions"], 2)             # shoe_7의 두 장
            self.assertEqual(row["images"], 16)
        self.assertTrue(aggregate.meets_r51(factors["틀"]))
        self.assertFalse(aggregate.meets_r51(factors["top"]))   # 효과 없음
        text = aggregate.factor_markdown(factors)
        self.assertIn("| 틀 | notop | current_notop → open_notop | 6 | 1 | 1 | 10 | 2/16 |", text)

    def test_three_regressions_reject_the_factor(self):
        key, docs = self._key_and_doc(open_bonus=[2, 2, 2, 2, 2, 2, -1, 0])
        judgments = docs[0]["judgments"]
        judgments["7open_notop1"] = judged(2)      # shoe_7 run 1도 퇴행
        factors = aggregate.factor_effects(docs, key, LAYOUT)
        notop = next(r for r in factors["틀"] if r["split"] == "notop")
        self.assertEqual(notop["regressions"], 3)
        self.assertFalse(aggregate.meets_r51(factors["틀"]))

    def test_calibration_report_counts_changed_images(self):
        key = {f"c{i}": {"condition": "calibration", "shoe": "s1", "run": None,
                         "calibration": {"pattern_accuracy": "보통", "heel": GOOD, "id": f"old{i}",
                                         "condition": "control", "run": 1}} for i in range(4)}
        doc = {"shoe": "s1", "best": None, "judgments": {
            "c0": judged(6, heel=GOOD, accuracy="보통"),                   # 같음
            "c1": judged(6, heel=GOOD, accuracy="좋음"),                   # 정확도 다름
            "c2": judged(6, heel="틀을 벗어남", accuracy="보통"),           # 뒤축 다름
        }}
        report = aggregate.calibration_report([doc], key)
        self.assertEqual((report["total"], report["judged"], report["changed"]), (4, 3, 2))
        self.assertEqual((report["accuracy_changed"], report["heel_changed"]), (1, 1))
        self.assertTrue(report["comparable"])
        doc["judgments"]["c3"] = judged(6, heel="틀을 벗어남", accuracy="나쁨")
        self.assertFalse(aggregate.calibration_report([doc], key)["comparable"])
        self.assertIn("실험 간 비교", aggregate.calibration_markdown(aggregate.calibration_report([doc], key)))


if __name__ == "__main__":
    unittest.main()
