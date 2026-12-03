"""2026-12-01 후속 실험의 프롬프트 변형 테스트. 원본과 다른 문장은 지정한 것뿐이어야 한다."""

import json
import unittest

from scripts.experiments.direct_color_pattern import prompt_variants as variants

BASE = json.loads(variants.BASE_DIRECT_PROMPT)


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


# 운영 프롬프트를 v2로 바꾸기 전(2026-12-03)의 실험 프롬프트 SHA-256. 실험 3·4·5 조건은 실험 기록
# (runs.jsonl)의 prompt 해시와도 같다. 운영 프롬프트가 바뀌어도 실험 재현이 깨지지 않아야 한다 (D1).
FROZEN_SHA256 = {
    "BASE_DIRECT_PROMPT": "ed14b882b0870fbda023a754fe35b2a5d8797a6ee56b5d2a873a8a6a3965728b",
    "HEEL_HALVES_PROMPT": "d16a8e2714b82704ef2796d9ef32e363732c2314faf1bbd51d7a5724052879b4",
    "HEEL_HALVES_TOP_PROMPT": "08a891b302128c62ce15798be1d716a2cf33112827f44ffdabacea8ad4faae2f",
    "HEEL_STRICT_PROMPT": "dcfc8ab977cb0203ef25950e5fc2e5a4ce55428579ec1c3d20a06279f487d723",
    "MIRROR_TOP_PROMPT": "8338bb4f3a435415cdb6418325a5f7505a78ddaf66130bb304954f466d260df9",
    "TOE_STOP_PROMPT": "3f56a4dd9fadec841872d9c00cc58d20e46ef6951726a3158f0d8369eb993311",
    "V2_BASE_PROMPT": "34cacf9bbc74cdcc5e19bfdabc69851d3384b724d46ae4ed8685b27f211caf3c",
    "V2_TOELABEL_PROMPT": "e399d47a974946f7c2e5c24312389d806292e9e0b72f02883f83cb76b5617c1a",
    "V2_TOP_PROMPT": "1f01926077e5cd28aa1d9c4389de677ac3655127ce530a2827b1ec7800c3626d",
}


class ExperimentPromptsAreFrozenTest(unittest.TestCase):
    def test_every_experiment_prompt_is_byte_identical_to_the_one_that_was_run(self):
        import hashlib
        for name, digest in FROZEN_SHA256.items():
            text = getattr(variants, name)
            self.assertEqual(hashlib.sha256(text.encode("utf-8")).hexdigest(), digest, name)


class ReplaceOnceTest(unittest.TestCase):
    def test_a_target_that_is_missing_or_repeated_fails_loudly(self):
        with self.assertRaises(ValueError):
            variants.replace_once("abc", "x", "y")
        with self.assertRaises(ValueError):
            variants.replace_once("aa", "a", "b")
        self.assertEqual(variants.replace_once("abc", "b", "B"), "aBc")


if __name__ == "__main__":
    unittest.main()
