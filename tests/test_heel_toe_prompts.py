"""2026-12-01 후속 실험의 프롬프트 변형 테스트. 원본과 다른 문장은 지정한 것뿐이어야 한다."""

import json
import unittest

from scripts.experiments.direct_color_pattern import prompt_variants as variants
from services.color_pattern_direct.prompts import DIRECT_UNFOLD_PROMPT

BASE = json.loads(DIRECT_UNFOLD_PROMPT)


def changed_items(prompt: str) -> dict:
    """(키, 위치) → 문장. 원본과 다른 항목만. 키 목록은 같아야 한다."""
    new = json.loads(prompt)
    assert list(new) == list(BASE)
    return {k: [t for t in new[k] if t not in BASE[k]] for k in new if new[k] != BASE[k]}


class HeelStrictTest(unittest.TestCase):
    def test_only_the_two_duplicate_allowance_sentences_change(self):
        new = json.loads(variants.HEEL_STRICT_PROMPT)
        self.assertEqual(set(changed_items(variants.HEEL_STRICT_PROMPT)), {"priority", "count_rule"})
        self.assertEqual(new["priority"][8],
                         "***3순위 보충 — 사진에서 뒤축 중앙에 좌우 구분 없이 놓인 것은 실물에 딱 하나뿐이다. "
                         "뒤축 절개선이 그것을 관통하니 절개선 양쪽에 절반씩 나뉘어 놓인다. "
                         "양쪽에 온전한 것을 하나씩 그리면 실패야. 그렇다고 뒤축 절개를 없애서는 절대 안 된다***")
        self.assertEqual(new["count_rule"][4],
                         "**뒤축 중앙에 좌우 구분 없이 놓인 요소는 실물에 하나야. "
                         "뒤축 절개선이 관통해 절반씩 갈리는 것이 맞아. "
                         "양쪽에 온전한 것을 하나씩 그리면 실패야. 그렇다고 절개를 없애는 것으로 해결하지는 마**")
        for key in new:
            if key not in ("priority", "count_rule"):
                self.assertEqual(new[key], BASE[key])
        for i, (a, b) in enumerate(zip(new["priority"], BASE["priority"])):
            if i != 8:
                self.assertEqual(a, b)
        for i, (a, b) in enumerate(zip(new["count_rule"], BASE["count_rule"])):
            if i != 4:
                self.assertEqual(a, b)
        self.assertNotIn("반으로 나누기 어려우면 양쪽에 하나씩 두어도 되지만", variants.HEEL_STRICT_PROMPT)


class ToeStopTest(unittest.TestCase):
    def test_only_one_item_is_added_right_after_the_toe_cut_item(self):
        new = json.loads(variants.TOE_STOP_PROMPT)
        self.assertEqual(set(changed_items(variants.TOE_STOP_PROMPT)), {"fit_rule"})
        anchor = BASE["fit_rule"].index("***그 아래쪽 가운데에 위로 파고든 좁은 V자 틈이 앞코 절개야***")
        expected = list(BASE["fit_rule"])
        expected.insert(anchor + 1, "***앞코 절개는 가이드라인의 V자 틈이 끝나는 자리에서 멈춰. "
                                    "그보다 위로 올라가 vamp나 lace cage를 가르면 실패야***")
        self.assertEqual(new["fit_rule"], expected)


class ReplaceOnceTest(unittest.TestCase):
    def test_a_target_that_is_missing_or_repeated_fails_loudly(self):
        with self.assertRaises(ValueError):
            variants.replace_once("abc", "x", "y")
        with self.assertRaises(ValueError):
            variants.replace_once("aa", "a", "b")
        self.assertEqual(variants.replace_once("abc", "b", "B"), "aBc")


if __name__ == "__main__":
    unittest.main()
