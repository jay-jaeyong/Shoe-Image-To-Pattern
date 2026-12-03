"""라벨 없는 틀 비교 실험의 프롬프트 변형 테스트.

LABEL_COMPARE_PROMPT(2026-12-03 운영 프롬프트)와 다른 항목은 아래 목록뿐이어야 한다. 기대 문장은 직접 적은 고정 문구다.
"""

import json
import unittest

from scripts.experiments.direct_color_pattern import prompt_variants as variants

BASE = json.loads(variants.LABEL_COMPARE_PROMPT)
LAT, MED = "바깥쪽 측면(lateral) 자리인 오른쪽 반쪽", "안쪽 측면(medial) 자리인 왼쪽 반쪽"

CHANGED = {
    ("input", 1): (f"***lateral과 medial 두 사진은 서로 다른 면이야. {LAT}은 lateral 사진대로, {MED}은 "
                   "medial 사진대로 그려. 한 사진을 반전해서 반대쪽 반쪽에 쓰면 실패야***"),
    ("reconstruct_rule", 1): ("***가이드라인의 오른쪽 반쪽이 바깥쪽 측면(lateral) 자리, 왼쪽 반쪽이 안쪽 측면(medial) "
                              "자리야***"),
    ("reconstruct_rule", 2): ("***그러니 두 반쪽은 서로 다른 면이야. 한쪽 면에만 있는 부품은 그 면의 자리인 반쪽에만 "
                              "놓아. 반대쪽 반쪽에 거울상으로 옮겨 놓으면 실패야***"),
    ("reconstruct_rule", 12): (f"***바깥쪽 면에만 있으면 {LAT}에만, 안쪽 면에만 있으면 {MED}에만 그려. "
                               "반대쪽 반쪽에서 빼는 것이지 패턴에서 지우는 게 아니야***"),
    ("fit_rule", 11): ("***두 반쪽과 절개면의 자리는 무엇을 어디에 놓으라는 지시일 뿐이야. 그 지시를 따르려고 외곽 "
                       "형태를 바꾸지 마. 외곽은 언제나 가이드라인 그대로야***"),
    ("heel_rule", 6): "**가이드라인 위쪽 변의 왼쪽 구간과 오른쪽 구간이 절개면이야**",
    ("heel_rule", 8): ("뒤쪽(heel) 사진이 뒤에서 정면으로 찍은 사진이면, 바깥쪽(lateral) 절반은 왼발이면 사진 왼쪽, "
                       f"오른발이면 사진 오른쪽이야. 그 절반은 {LAT}의 절개면에, 나머지 절반은 {MED}의 절개면에 놓여"),
    ("heel_rule", 10): "***두 절개면은 한 자리를 자른 두 단면이야. 서로 다른 두 자리가 아니야***",
    ("heel_rule", 11): (f"실물 뒤축 중앙을 지나던 로고·글자·무늬는 {LAT}의 '절개면' 옆에 절반, {MED}의 '절개면' 옆에 "
                        "나머지 절반으로 나뉘어 놓이는 것이 맞아"),
    ("background_rule", 2): ("**단, 신발 원단에 원래 박혀 있는 로고와 글자는 실물의 일부니까 그대로 둬. 실물에 없는 "
                             "부위 이름·화살표·지시선 같은 설명 표시는 모두 결과물에 남기면 안 돼**"),
}
# 틀에 적힌 라벨을 결과물에 옮기지 말라는 것만이 목적인 문장 (라벨 목록 문장과 라벨 글자 두 문장)
REMOVED = {("guideline_rule", 2), ("guideline_rule", 3), ("guideline_rule", 8)}


class NoLabelPromptTest(unittest.TestCase):
    def test_only_the_listed_sentences_differ_from_the_label_compare_prompt(self):
        expected = json.loads(variants.LABEL_COMPARE_PROMPT)
        for (key, index), text in CHANGED.items():
            expected[key][index] = text
        for key, index in sorted(REMOVED, reverse=True):
            del expected[key][index]
        self.assertEqual(json.loads(variants.NOLABEL_PROMPT), expected)

    def test_removed_sentences_are_the_label_ones_and_the_outline_sentence_stays(self):
        for key, index in REMOVED:
            self.assertIn("라벨", BASE[key][index])
        guideline = json.loads(variants.NOLABEL_PROMPT)["guideline_rule"]
        self.assertTrue(any(t.startswith("***가이드라인의 외곽선은 원단을 놓을 자리를") for t in guideline))

    def test_nothing_refers_to_text_written_on_the_guideline(self):
        for phrase in ("라고 적힌", "라고 적혀", "적힌 라벨", "이름이 적힌", "가이드라인에 적힌"):
            self.assertNotIn(phrase, variants.NOLABEL_PROMPT)


if __name__ == "__main__":
    unittest.main()
