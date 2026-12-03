"""가이드라인 기본 경로 검증 테스트.

`scripts/_common.DEFAULT_GUIDE`가 가리키는 파일이 실제로 존재하고,
`inputs/guides/` 아래에 있는지 확인한다. 파일을 옮기고 상수를 안 옮기거나
그 반대인 경우 여기서 걸린다.
"""

import unittest
from pathlib import Path

from scripts._common import DEFAULT_GUIDE


class DefaultGuidePathTest(unittest.TestCase):
    def test_default_guide_exists(self):
        self.assertTrue(
            DEFAULT_GUIDE.is_file(),
            f"기본 가이드라인을 찾을 수 없습니다: {DEFAULT_GUIDE}",
        )

    def test_default_guide_is_the_v2_two_by_three_frame_under_inputs_guides(self):
        """2K·2:3 출력과 같은 비율의 v2 틀이 기본이다 (scripts/make_guideline_v2.py가 만든다)."""
        self.assertEqual(DEFAULT_GUIDE, Path("inputs/guides/guideline_v2_2x3.png"))


if __name__ == "__main__":
    unittest.main()
