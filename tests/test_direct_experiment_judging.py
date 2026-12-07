"""바로 생성 실험의 판정 화면 생성기와 집계기 테스트."""

import json
import re
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from PIL.PngImagePlugin import PngInfo

from scripts.experiments.direct_color_pattern import aggregate, make_judging

CONDITIONS = ("upgraded", "direct_google", "direct_openai")


class JudgingTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.results = self.tmp / "results"
        for condition in CONDITIONS:
            # 공급자마다 출력 크기와 비율이 다르고, 메타데이터나 투명도가 붙어 있을 수 있다.
            size = (60, 100) if condition == "direct_openai" else (40, 60)
            info = PngInfo()
            info.add_text("Comment", condition)
            for n in range(1, 5):
                path = self.results / condition / "shoe_a" / f"run_{n}.png"
                path.parent.mkdir(parents=True, exist_ok=True)
                if condition == "direct_google":
                    Image.new("RGBA", size, (0, 0, 200, 0)).save(path, pnginfo=info)
                else:
                    Image.new("RGB", size, (0, 0, 200)).save(path, pnginfo=info)
        self.features = {"shoe_a": ["앞코 로고", "뒤축 탭"]}
        self.out = self.tmp / "judging"

    def _build(self):
        return make_judging.build(self.features, self.results, self.out, seed=7)

    def test_page_shows_twelve_blinded_images_with_every_choice(self):
        (html_path,), key_path = self._build()
        html = html_path.read_text(encoding="utf-8")
        for name in CONDITIONS + ("google", "openai"):
            self.assertNotIn(name, html)
        srcs = re.findall(r'<img src="([^"]+)"', html)
        self.assertEqual(len(srcs), 12)
        self.assertTrue(all((html_path.parent / s).exists() for s in srcs))
        for choice in ("제자리", "바뀜", "양쪽 복제", "사라짐", "반쪽 두 개", "통째 중복", "틈 닫힘",
                       "패턴 정확도", "나쁨", "보통", "좋음", "평가 이유"):
            self.assertIn(choice, html)
        # 특징 2개 × 4 + 뒤축 3 + 패턴 정확도 3
        self.assertEqual(html.count('type="radio"'), 12 * (2 * 4 + 3 + 3))
        self.assertEqual(html.count("<textarea"), 12)
        self.assertIn("저장", html)
        # 저장 JSON에 새 항목이 들어간다 (집계기가 읽는 키 이름).
        self.assertIn("pattern_accuracy", html)
        self.assertIn("reason", html)

    def test_images_can_be_zoomed_without_any_external_resource(self):
        (html_path,), _ = self._build()
        html = html_path.read_text(encoding="utf-8")
        self.assertIn('id="zoom"', html)            # 전체 창 확대 오버레이
        for control in ('id="zoom-in"', 'id="zoom-out"', 'id="zoom-close"'):
            self.assertIn(control, html)
        for event in ('"wheel"', '"pointerdown"', '"keydown"'):
            self.assertIn(event, html)
        for external in ("http://", "https://", "<script src", "<link"):
            self.assertNotIn(external, html)

    def test_copies_share_one_canvas_size_and_carry_no_metadata(self):
        (html_path,), _ = self._build()
        copies = [Image.open(p) for p in html_path.parent.glob("*.png")]
        self.assertEqual(len(copies), 12)
        self.assertEqual({im.size for im in copies}, {(60, 100)})
        self.assertTrue(all("Comment" not in im.info for im in copies))
        # 비율이 달라도 여백 테두리가 생기지 않는다. 투명 픽셀은 흰색이 된다.
        corners = sorted({im.convert("RGB").getpixel((0, 0)) for im in copies})
        self.assertEqual(corners, [(0, 0, 200), (255, 255, 255)])
        self.assertEqual(sum(1 for im in copies if im.convert("RGB").getpixel((0, 0)) == (255, 255, 255)), 4)

    def test_rebuilding_without_force_keeps_the_key_so_an_export_still_aggregates(self):
        (html_path,), key_path = self._build()
        key = json.loads(key_path.read_text(encoding="utf-8"))
        export = {"shoe": "shoe_a", "judgments": {
            i: {"features": {"앞코 로고": "제자리", "뒤축 탭": "제자리"}, "heel": "반쪽 두 개"}
            for i in key}}
        with self.assertRaises(FileExistsError):
            make_judging.build(self.features, self.results, self.out, seed=8)
        counts = aggregate.count([export], json.loads(key_path.read_text(encoding="utf-8")),
                                 self.features)
        self.assertEqual(counts[("shoe_a", "direct_google")]["제자리"], 8)
        make_judging.build(self.features, self.results, self.out, seed=8, force=True)
        self.assertNotEqual(json.loads(key_path.read_text(encoding="utf-8")).keys(), key.keys())

    def test_key_lives_outside_the_page_and_maps_every_id_back(self):
        (html_path,), key_path = self._build()
        key = json.loads(key_path.read_text(encoding="utf-8"))
        self.assertNotEqual(key_path.parent, html_path.parent)
        ids = set(re.findall(r'data-id="([^"]+)"', html_path.read_text(encoding="utf-8")))
        self.assertEqual(ids, set(key))
        self.assertEqual(sorted(v["condition"] for v in key.values()),
                         sorted(CONDITIONS * 4))

    def test_order_is_shuffled_not_grouped_by_condition(self):
        (html_path,), key_path = self._build()
        key = json.loads(key_path.read_text(encoding="utf-8"))
        order = re.findall(r'data-id="([^"]+)"', html_path.read_text(encoding="utf-8"))
        shown = [key[i]["condition"] for i in dict.fromkeys(order)]
        grouped = sorted(shown, key=CONDITIONS.index)
        self.assertNotEqual(shown, grouped)


class AggregateTest(unittest.TestCase):
    KEY = {
        "a1": {"condition": "upgraded", "shoe": "shoe_a", "run": 1},
        "b2": {"condition": "direct_openai", "shoe": "shoe_a", "run": 2},
        "c3": {"condition": "direct_openai", "shoe": "shoe_a", "run": 3},
        "d4": {"condition": "direct_google", "shoe": "shoe_a", "run": 1},
    }
    FEATURES = {"shoe_a": ["앞코 로고", "뒤축 탭"], "shoe_b": ["앞코 로고"]}

    def test_counts_are_unblinded_per_condition_and_shoe(self):
        judgments = {"shoe": "shoe_a", "judgments": {
            "a1": {"features": {"앞코 로고": "제자리", "뒤축 탭": "바뀜"}, "heel": "반쪽 두 개",
                   "pattern_accuracy": "좋음", "reason": "뒤축이 잘 갈렸다"},
            "b2": {"features": {"앞코 로고": "양쪽 복제", "뒤축 탭": None}, "heel": "틈 닫힘",
                   "pattern_accuracy": "나쁨", "reason": None},
            "c3": {"features": {"앞코 로고": None, "뒤축 탭": None}, "heel": None,
                   "pattern_accuracy": None, "reason": None},
        }}
        counts = aggregate.count([judgments], self.KEY, self.FEATURES)
        self.assertEqual(counts[("shoe_a", "upgraded")],
                         {"제자리": 1, "바뀜": 1, "반쪽 두 개": 1, "좋음": 1, "판정": 1})
        self.assertEqual(counts[("shoe_a", "direct_openai")],
                         {"양쪽 복제": 1, "미판정": 3, "틈 닫힘": 1, "뒤축 미판정": 1,
                          "나쁨": 1, "정확도 미판정": 1, "판정": 1})
        # d4는 어느 판정 파일에도 없다. 그래도 미판정으로 센다 (패턴 정확도 포함).
        self.assertEqual(counts[("shoe_a", "direct_google")],
                         {"미판정": 2, "뒤축 미판정": 1, "정확도 미판정": 1})
        table = aggregate.to_markdown(counts, self.KEY, self.FEATURES)
        # 신발 | 조건 | 기대 | 있음 | 판정 | 제자리 | 바뀜 | 양쪽 복제 | 사라짐 | 미판정
        #   | 반쪽 두 개 | 통째 중복 | 틈 닫힘 | 뒤축 미판정 | 나쁨 | 보통 | 좋음 | 정확도 미판정
        self.assertIn("| shoe_a | upgraded | 4 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 1 | 0 |", table)
        self.assertIn("| shoe_a | direct_openai | 4 | 2 | 1 | 0 | 0 | 1 | 0 | 3 | 0 | 0 | 1 | 1 | 1 | 0 | 0 | 1 |", table)
        self.assertIn("| shoe_a | direct_google | 4 | 1 | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 1 |", table)
        # 이미지가 하나도 없는 신발도 명단에 있으면 0으로 나온다.
        for condition in CONDITIONS:
            self.assertIn(f"| shoe_b | {condition} | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |", table)

    def test_reasons_are_grouped_by_shoe_and_condition_after_unblinding(self):
        judgments = {"shoe": "shoe_a", "judgments": {
            "a1": {"features": {}, "heel": None, "pattern_accuracy": "좋음", "reason": "뒤축이 잘 갈렸다"},
            "b2": {"features": {}, "heel": None, "pattern_accuracy": "나쁨", "reason": "스우시가 양쪽에 있다"},
            "c3": {"features": {}, "heel": None, "pattern_accuracy": "보통", "reason": "  "},
        }}
        text = aggregate.reasons_markdown([judgments], self.KEY)
        self.assertIn("## shoe_a", text)
        upgraded, openai = text.index("### upgraded"), text.index("### direct_openai")
        self.assertLess(upgraded, openai)                    # CONDITIONS 순서
        self.assertIn("- run 1 (a1, 좋음): 뒤축이 잘 갈렸다", text)
        self.assertIn("- run 2 (b2, 나쁨): 스우시가 양쪽에 있다", text)
        self.assertNotIn("c3", text)                         # 빈 이유는 싣지 않는다

    def test_overlapping_ids_across_exports_are_rejected_naming_both_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second = Path(tmp) / "judgments_a.json", Path(tmp) / "judgments_a (1).json"
            for path in (first, second):
                path.write_text(json.dumps({"shoe": "shoe_a", "judgments": {
                    "a1": {"features": {}, "heel": "틈 닫힘"}}}), encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                aggregate.load_exports([first, second])
        self.assertIn(first.name, str(ctx.exception))
        self.assertIn(second.name, str(ctx.exception))


HEEL_TOE = ("control", "heel_strict", "toe_stop")
NEW_HEEL = ("로고·무늬가 절반씩 나뉨", "양쪽에 온전히 중복", "틈이 닫히거나 이어짐", "뒤축 모양이 틀을 벗어남")
TOE = ("V자 틈에서 멈춤", "vamp까지 이어짐", "lace cage까지 이어짐")


class HeelToeJudgingTest(unittest.TestCase):
    """2026-12-01 후속 실험: 대조군·heel_strict·toe_stop, 새 뒤축 선택지와 앞코 절개 항목."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.results = self.tmp / "results"
        for condition in HEEL_TOE:
            for n in range(1, 5):
                path = self.results / condition / "shoe_a" / f"run_{n}.png"
                path.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (40, 60)).save(path)
        self.features = {"shoe_a": ["앞코 로고"]}
        self.layout = make_judging.LAYOUTS["heel_toe"]

    def test_layout_matches_the_follow_up_plan(self):
        self.assertEqual(self.layout.conditions, HEEL_TOE)
        self.assertEqual(self.layout.heel_choices, NEW_HEEL)
        self.assertEqual(self.layout.toe_choices, TOE)
        old = make_judging.LAYOUTS["direct"]
        self.assertEqual(old.heel_choices, ("반쪽 두 개", "통째 중복", "틈 닫힘"))
        self.assertEqual(old.toe_choices, ())

    def test_page_has_new_heel_and_toe_items_and_hides_conditions(self):
        (html_path,), key_path = make_judging.build(
            self.features, self.results, self.tmp / "judging", seed=3, layout=self.layout)
        html = html_path.read_text(encoding="utf-8")
        for name in HEEL_TOE:
            self.assertNotIn(name, html)
        for choice in NEW_HEEL + TOE + ("앞코 절개", "패턴 정확도", "평가 이유"):
            self.assertIn(choice, html)
        # 특징 1 × 4 + 뒤축 4 + 앞코 절개 3 + 패턴 정확도 3
        self.assertEqual(html.count('type="radio"'), 12 * (4 + 4 + 3 + 3))
        self.assertIn("toe_cut", html)
        self.assertIn('id="zoom"', html)
        key = json.loads(key_path.read_text(encoding="utf-8"))
        self.assertEqual(sorted(v["condition"] for v in key.values()), sorted(HEEL_TOE * 4))

    def test_old_pages_have_no_toe_item(self):
        results = self.tmp / "old"
        path = results / "upgraded" / "shoe_a" / "run_1.png"
        path.parent.mkdir(parents=True)
        Image.new("RGB", (4, 6)).save(path)
        (html_path,), _ = make_judging.build(self.features, results, self.tmp / "old_judging", seed=1)
        html = html_path.read_text(encoding="utf-8")
        self.assertNotIn("앞코 절개", html)
        self.assertNotIn(NEW_HEEL[0], html)

    def test_aggregate_counts_new_heel_and_toe_choices(self):
        key = {"a1": {"condition": "control", "shoe": "shoe_a", "run": 1},
               "b1": {"condition": "toe_stop", "shoe": "shoe_a", "run": 1}}
        doc = {"shoe": "shoe_a", "judgments": {
            "a1": {"features": {"앞코 로고": "제자리"}, "heel": "양쪽에 온전히 중복",
                   "toe_cut": "vamp까지 이어짐", "pattern_accuracy": "보통", "reason": "앞코가 갈림"},
        }}
        counts = aggregate.count([doc], key, self.features, layout=self.layout)
        self.assertEqual(counts[("shoe_a", "control")],
                         {"제자리": 1, "양쪽에 온전히 중복": 1, "vamp까지 이어짐": 1, "보통": 1, "판정": 1})
        self.assertEqual(counts[("shoe_a", "toe_stop")],
                         {"미판정": 1, "뒤축 미판정": 1, "앞코 미판정": 1, "정확도 미판정": 1})
        table = aggregate.to_markdown(counts, key, self.features, layout=self.layout)
        header = table.splitlines()[0]
        for column in NEW_HEEL + TOE + ("앞코 미판정",):
            self.assertIn(column, header)
        self.assertNotIn("반쪽 두 개", header)
        # 신발 | 조건 | 기대 | 있음 | 판정 | 특징 4 | 미판정 | 뒤축 4 | 뒤축 미판정 | 앞코 3 | 앞코 미판정 | 정확도 3 | 정확도 미판정
        self.assertIn("| shoe_a | control | 4 | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 1 | 0 | 0 |", table)
        self.assertIn("| shoe_a | heel_strict | 4 | 0 | 0 |", table)
        reasons = aggregate.reasons_markdown([doc], key, layout=self.layout)
        self.assertIn("### control", reasons)
        self.assertIn("앞코가 갈림", reasons)

if __name__ == "__main__":
    unittest.main()
