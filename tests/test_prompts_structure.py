"""프롬프트 상수가 비어 있지 않은지, 라벨 값이 그대로인지 확인한다."""

import unittest

from services.color_pattern.prompts import PART_SURVEY_PROMPT, PATTERN_UNFOLD_PROMPT
from services.sketch_pattern.prompts import LINE_ART_PROMPT, ORIGINAL_PATTERN_LABEL


class PromptsNotEmptyTest(unittest.TestCase):
    def test_part_survey_prompt_is_not_empty(self):
        self.assertTrue(PART_SURVEY_PROMPT)

    def test_pattern_unfold_prompt_is_not_empty(self):
        self.assertTrue(PATTERN_UNFOLD_PROMPT)

    def test_line_art_prompt_is_not_empty(self):
        self.assertTrue(LINE_ART_PROMPT)


class OriginalPatternLabelTest(unittest.TestCase):
    def test_label_value_is_unchanged(self):
        self.assertEqual(ORIGINAL_PATTERN_LABEL, "원본 컬러 패턴")



def _all_prompts() -> dict[str, str]:
    """운영 프롬프트와 실험용 변형 전부. 새 *_PROMPT 상수도 자동으로 포함된다."""
    from scripts.experiments.direct_color_pattern import prompt_variants
    from services.color_pattern import prompts as color_prompts
    from services.color_pattern_direct import prompts as direct_prompts
    from services.sketch_pattern import prompts as sketch_prompts

    found = {}
    for module in (color_prompts, direct_prompts, sketch_prompts, prompt_variants):
        for name, value in vars(module).items():
            if name.isupper() and isinstance(value, str) and (name.endswith("_PROMPT") or name.endswith("_LABEL")):
                found[f"{module.__name__}.{name}"] = value
    return found


# 특정 브랜드·모델에만 해당하는 낱말. "같은 브랜드의 다른 인기 모델"처럼 특정 신발을
# 가리키지 않는 일반 표현은 여기에 걸리지 않는다.
FORBIDDEN = (
    "삼선", "스우시", "swoosh", "three stripes",
    "아디다스", "adidas", "나이키", "nike", "아식스", "asics", "뉴발란스", "new balance",
    "리복", "reebok", "퓨마", "puma", "컨버스", "converse", "반스", "vans", "조던", "jordan",
    "에어맥스", "air max", "에어유닛", "카야노", "kayano", "소노마", "sonoma", "샥스", "shox",
    "보메로", "vomero", "라이트블레이즈", "liteblaze", "아디스타", "adistar", "gel-",
)


class NoBrandSpecificWordsTest(unittest.TestCase):
    def test_no_prompt_names_a_brand_model_or_brand_specific_part(self):
        prompts = _all_prompts()
        self.assertGreaterEqual(len(prompts), 6)
        for name in ("V2_BASE_PROMPT", "V2_TOELABEL_PROMPT", "NOLABEL_PROMPT"):   # 실험 5·라벨 없는 틀 프롬프트도 검사 대상
            self.assertIn(f"scripts.experiments.direct_color_pattern.prompt_variants.{name}", prompts)
        # 운영 바로 생성 프롬프트(R5)도 검사 대상이다
        self.assertIn("services.color_pattern_direct.prompts.DIRECT_UNFOLD_PROMPT", prompts)
        for name, text in prompts.items():
            lowered = text.lower()
            for word in FORBIDDEN:
                self.assertFalse(word in lowered, f"{name}에 '{word}'가 있습니다")

if __name__ == "__main__":
    unittest.main()
