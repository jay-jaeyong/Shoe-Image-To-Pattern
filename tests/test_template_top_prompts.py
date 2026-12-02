"""실험 3(template_top) 프롬프트 변형 테스트. 원본과 다른 항목은 R47이 정한 것뿐이어야 한다."""

import json
import unittest

from scripts.experiments.direct_color_pattern import prompt_variants as variants
from services.color_pattern_direct.prompts import DIRECT_UNFOLD_PROMPT

BASE = json.loads(DIRECT_UNFOLD_PROMPT)
HEEL_HALVES = ("뒤쪽(heel) 사진은 미리 반으로 잘라 두 장으로 줬어. '바깥쪽(lateral) 절반'은 왼쪽 반쪽(바깥쪽 측면)의 "
               "절개면에, '안쪽(medial) 절반'은 오른쪽 반쪽(안쪽 측면)의 절개면에 놓아. 사진의 잘린 변이 절개면이야")
INPUT_0 = ("앞쪽 사진들: '바깥쪽 측면(lateral)', '안쪽 측면(medial)' 실물 사진과, '뒤쪽에서 본 모습(heel)'을 "
           "반으로 자른 두 장('바깥쪽(lateral) 절반', '안쪽(medial) 절반')이 이번 요청에 들어와 있어. "
           "이 사진들을 직접 보고 부품 형태와 무늬를 대조해")

MULTIVIEW_1 = ("'뒤쪽에서 본 모습(heel)'의 두 반쪽은 뒤축 중앙에서 미리 잘라 둔 거야. "
               "바깥쪽(lateral) 절반에는 바깥쪽 면, 안쪽(medial) 절반에는 안쪽 면이 보여")
MULTIVIEW_2 = "'뒤쪽에서 본 모습(heel)'의 두 반쪽은 뒤축의 각 면이 옆면과 만나는 부품 경계를 확인할 때 봐"
RECONSTRUCT_7 = ("**'뒤쪽에서 본 모습(heel)'의 두 반쪽에 안쪽면 가장자리가 조금이라도 보이면 그 근거를 먼저 쓰고, "
                 "거기서도 안 보이는 부분만 대칭으로 채워**")


def expected_notop() -> dict:
    d = json.loads(DIRECT_UNFOLD_PROMPT)
    i = d["heel_rule"].index(BASE["heel_rule"][8])
    d["heel_rule"][i:i + 2] = [HEEL_HALVES]
    d["input"][0] = INPUT_0
    # heel 반쪽은 미리 잘라 줬으므로 정후면/쿼터 뷰 구분이 없다.
    d["multiview_rule"][1] = MULTIVIEW_1
    d["multiview_rule"][2] = MULTIVIEW_2
    d["reconstruct_rule"][7] = RECONSTRUCT_7
    return d


class TemplateTopPromptTest(unittest.TestCase):
    def test_notop_changes_only_the_heel_orientation_and_the_heel_input_description(self):
        self.assertTrue(BASE["heel_rule"][9].startswith("뒤쪽(heel) 사진이 비스듬히 찍혔으면"))
        self.assertEqual(json.loads(variants.HEEL_HALVES_PROMPT), expected_notop())

    def test_top_additionally_points_the_instep_at_the_top_photo(self):
        expected = expected_notop()
        expected["input"][4] = ("앞쪽(front) 사진은 이번 요청에 없어. 발등과 끈구멍 줄의 모양은 "
                                "'위에서 본 모습(top)' 사진을 근거로 삼아")
        expected["multiview_rule"][0] = BASE["multiview_rule"][0].replace(
            "발등 위는 lateral·medial 사진에 보이는 부분을 따라", "발등 위는 '위에서 본 모습(top)' 사진을 봐")
        self.assertNotEqual(expected["multiview_rule"][0], BASE["multiview_rule"][0])
        self.assertEqual(json.loads(variants.HEEL_HALVES_TOP_PROMPT), expected)


if __name__ == "__main__":
    unittest.main()
