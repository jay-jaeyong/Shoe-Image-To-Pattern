"""실험 4(v2_template) 프롬프트 변형 테스트 (R56, R57, D13).

원본 DIRECT_UNFOLD_PROMPT와 다른 항목은 아래 목록뿐이어야 한다. 기대값은 원본 항목에서
문장을 직접 고쳐 만든다.
"""

import json
import unittest

from scripts.experiments.direct_color_pattern import prompt_variants as variants
from services.color_pattern_direct.prompts import DIRECT_UNFOLD_PROMPT

BASE = json.loads(DIRECT_UNFOLD_PROMPT)
EYESTAY = "아일릿 스테이(Eyestay)"
LAT, MED = "'바깥쪽 측면(lateral)'이라고 적힌 반쪽", "'안쪽 측면(medial)'이라고 적힌 반쪽"


def expected_common() -> dict:
    d = json.loads(DIRECT_UNFOLD_PROMPT)
    # top 사진
    d["input"][0] = ("앞쪽 네 사진: '바깥쪽 측면(lateral)', '안쪽 측면(medial)', '뒤쪽에서 본 모습(heel)', "
                     "'위에서 본 모습(top)' 실물 사진이 이번 요청에 들어와 있어. 네 사진을 직접 보고 부품 형태와 무늬를 대조해")
    d["input"][4] = f"앞쪽(front) 사진은 이번 요청에 없어. 발등과 {EYESTAY}의 모양은 '위에서 본 모습(top)' 사진을 근거로 삼아"
    d["multiview_rule"][0] = BASE["multiview_rule"][0].replace(
        "발등 위는 lateral·medial 사진에 보이는 부분을 따라", "발등 위는 '위에서 본 모습(top)' 사진을 봐")
    # 좌우 → 틀 라벨
    d["input"][1] = (f"***lateral과 medial 두 사진은 서로 다른 면이야. {LAT}은 lateral 사진대로, {MED}은 "
                     "medial 사진대로 그려. 한 사진을 반전해서 반대쪽 반쪽에 쓰면 실패야***")
    d["reconstruct_rule"][1] = ("***가이드라인의 두 반쪽에 각각 '바깥쪽 측면(lateral)', '안쪽 측면(medial)'이라고 "
                                "적혀 있어. 그 글자가 적힌 반쪽이 그 면의 자리야***")
    d["heel_rule"][8] = BASE["heel_rule"][8].replace(
        "그 절반은 왼쪽 반쪽(바깥쪽 측면)의 절개면에, 나머지 절반은 오른쪽 반쪽(안쪽 측면)의 절개면에 놓여",
        f"그 절반은 {LAT}의 절개면에, 나머지 절반은 {MED}의 절개면에 놓여")
    d["heel_rule"][11] = BASE["heel_rule"][11].replace(
        "왼쪽 '절개면' 옆에 절반, 오른쪽 '절개면' 옆에 나머지 절반",
        f"{LAT}의 '절개면' 옆에 절반, {MED}의 '절개면' 옆에 나머지 절반")
    # 아일릿 스테이 통일
    d["heel_rule"][20] = BASE["heel_rule"][20].replace("eyestay(아일릿 줄)", EYESTAY)
    d["part_rule"][0] = BASE["part_rule"][0].replace("아일릿 보강재", EYESTAY)
    d["part_rule"][2] = BASE["part_rule"][2].replace("아일릿(끈구멍) 줄 사이", f"{EYESTAY} 사이")
    d["empty_rule"][0] = BASE["empty_rule"][0].replace("아일릿 줄 사이", f"{EYESTAY} 사이")
    # 추가 항목
    d["empty_rule"][1:1] = ["설포(tongue)는 그리지 마. 설포가 있던 자리는 원단 없이 흰 빈 자리로 둬",
                            "신발끈은 그리지 마. 아일릿(끈구멍)은 끈 없이 빈 구멍으로 둬"]
    d["fit_rule"][3:3] = [f"토캡은 반드시 가운데를 갈라. 절개는 토캡 안에서 끝나야 하고, 토캡을 넘어 vamp나 "
                          f"{EYESTAY}로 올라가면 실패야"]
    return d


def expected_v2() -> dict:
    d = expected_common()
    old = BASE["fit_rule"][3]
    i = d["fit_rule"].index(old)
    d["fit_rule"][i] = ("가이드라인에는 바깥 한계선만 있어. 위쪽 변의 가운데 구간은 원단 가장자리가 아니야. "
                        f"발목 입구부터 {EYESTAY}까지 이어진 양쪽 면 사이는 원단이 없는 빈 자리야. 이 빈 자리는 "
                        "위쪽 변의 가운데에서 시작해 앞코 쪽으로 내려가고, tongue가 시작되는 곳에서 끝나. "
                        "폭과 모양은 사진의 실물대로 정하고, 그 자리를 원단으로 채우지 마")
    j = d["fit_rule"].index(BASE["fit_rule"][11])
    d["fit_rule"][j] = BASE["fit_rule"][11].replace(
        "아래는 V자로 뾰족하고 위는 뒤축이 벌어진 가이드라인 형태여야 해",
        "아래는 V자로 뾰족하고, 위는 가이드라인 위쪽 변의 왼쪽·오른쪽 구간을 따라 뒤축 두 끝이 놓이고 "
        "그 사이 가운데는 비어 있는 형태여야 해")
    # v2 틀에 없는 모양(가운데 구멍, 그려진 틈, 각 반쪽의 위쪽 긴 변)을 말하던 heel_rule 문장
    heel = d["heel_rule"]
    heel[6] = "**가이드라인 위쪽 변의 왼쪽 구간과 오른쪽 구간에 '절개면'이라고 적혀 있어. 그 두 구간이 절개면이야**"
    heel[7] = ("각 절개면에서 가운데 쪽 끝(발목 입구와 만나는 쪽)이 발목 입구 쪽 뒤축 윗부분이고, "
               "바깥 모서리 쪽 끝이 밑창에 닿는 뒤축 아랫부분이야")
    heel[13] = BASE["heel_rule"][13].replace(
        "두 단면은 가이드라인이 벌려 놓은 그 간격 그대로 떨어져 있어야 해",
        "두 단면은 발목 입구를 사이에 두고 좌우로 떨어져 있어야 해")
    assert heel[18] == BASE["heel_rule"][18] and heel[19] == BASE["heel_rule"][19]
    heel[18:20] = ["***뒤축 절개로 벌어진 빈 자리는 발목 입구부터 tongue가 시작되는 곳까지야. "
                   "그보다 아래로 내려와 vamp를 가르거나 앞코 절개와 만나면 실패야***"]
    return d


def expected_base() -> dict:
    """실험 5 공통(R64): 가이드라인의 표시를 "글자"로 부르던 네 문장만 "라벨"로."""
    d = expected_v2()
    d["reconstruct_rule"][1] = ("***가이드라인의 두 반쪽에 각각 '바깥쪽 측면(lateral)', '안쪽 측면(medial)'이라고 "
                                "적혀 있어. 그 라벨이 적힌 반쪽이 그 면의 자리야***")
    i = d["fit_rule"].index(BASE["fit_rule"][10])
    d["fit_rule"][i] = ("***가이드라인에 적힌 라벨은 무엇을 어디에 놓으라는 지시일 뿐이야. 그 지시를 따르려고 외곽 "
                        "형태를 바꾸지 마. 외곽은 언제나 가이드라인 그대로야***")
    d["guideline_rule"][2] = ("***가이드라인에 '절개면', '바깥쪽 측면(lateral)', '안쪽 측면(medial)'이라고 적힌 라벨은 "
                              "어디에 무엇을 놓으라는 지시일 뿐이야. 실물 원단에 없는 라벨이니까 결과물에 절대 쓰지 마***")
    d["guideline_rule"][3] = ("***그 라벨을 원단 위에 인쇄된 것처럼 그리거나, 자수·양각으로 새기거나, 배경에 남기면 "
                              "실패야. 지시를 지키되 라벨 자체는 지워***")
    return d


def expected_toelabel() -> dict:
    """R65: 라벨 목록에 '토캡 절개', 앞코 V자 틈 항목 바로 뒤에 설명 한 항목."""
    d = expected_base()
    d["guideline_rule"][2] = ("***가이드라인에 '절개면', '토캡 절개', '바깥쪽 측면(lateral)', '안쪽 측면(medial)'이라고 "
                              "적힌 라벨은 어디에 무엇을 놓으라는 지시일 뿐이야. 실물 원단에 없는 라벨이니까 결과물에 "
                              "절대 쓰지 마***")
    i = d["fit_rule"].index("***그 아래쪽 가운데에 위로 파고든 좁은 V자 틈이 앞코 절개야***")
    d["fit_rule"][i + 1:i + 1] = ["가이드라인 아래쪽의 '토캡 절개'라는 라벨은 V자 틈이 토캡을 가르는 절개라는 표시야. "
                                  "절개는 토캡 안에서 끝나"]
    return d


class V2TemplatePromptTest(unittest.TestCase):
    def test_mirror_top_changes_only_the_listed_sentences(self):
        self.assertEqual(json.loads(variants.MIRROR_TOP_PROMPT), expected_common())

    def test_v2_top_also_replaces_the_old_hole_description(self):
        self.assertEqual(json.loads(variants.V2_TOP_PROMPT), expected_v2())

    def test_mirror_heel_rule_is_untouched_except_the_left_right_and_eyestay_wording(self):
        for prompt in (variants.MIRROR_TOP_PROMPT,):
            heel = json.loads(prompt)["heel_rule"]
            changed = [i for i, (a, b) in enumerate(zip(heel, BASE["heel_rule"])) if a != b]
            self.assertEqual(changed, [8, 11, 20])
            self.assertIn("왼발이면 사진 왼쪽, 오른발이면 사진 오른쪽", heel[8])   # 사진 안의 좌우는 그대로

    def test_v2_never_describes_geometry_the_v2_template_lacks(self):
        for phrase in ("가운데 구멍", "그려진 틈", "벌려 놓은 그 간격", "틈이 끝나는 자리", "긴 변", "가이드라인의 틈",
                       "파인 쪽", "뒤축이 벌어진 가이드라인 형태"):
            self.assertNotIn(phrase, variants.V2_TOP_PROMPT)

    def test_no_left_or_right_half_wording_remains(self):
        for prompt in (variants.MIRROR_TOP_PROMPT, variants.V2_TOP_PROMPT):
            for phrase in ("왼쪽 반쪽", "오른쪽 반쪽", "왼쪽 '절개면'", "오른쪽 '절개면'", "아일릿 줄", "eyestay("):
                self.assertNotIn(phrase, prompt)

    def test_v2_base_calls_the_guideline_marks_labels(self):
        self.assertEqual(json.loads(variants.V2_BASE_PROMPT), expected_base())

    def test_v2_toelabel_also_names_and_explains_the_toe_cut_label(self):
        self.assertEqual(json.loads(variants.V2_TOELABEL_PROMPT), expected_toelabel())

    def test_logos_and_text_printed_on_the_shoe_are_still_called_text(self):
        for prompt in (variants.V2_BASE_PROMPT, variants.V2_TOELABEL_PROMPT):
            self.assertIn("**단, 신발 원단에 원래 박혀 있는 로고와 글자는 실물의 일부니까 그대로 둬. "
                          "새로 붙이는 설명 라벨만 금지야**", prompt)
            self.assertNotIn("적힌 글자", prompt)


if __name__ == "__main__":
    unittest.main()
