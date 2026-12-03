"""프롬프트 전/후 비교 페이지 테스트. 합성 폴더를 쓴다."""

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts import make_prompt_compare

CLEANED = "color_pattern_direct/step_1_direct_unfold_generated_01.png"


def save(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (4, 6)).save(path)


class MakePromptCompareTest(unittest.TestCase):
    def test_each_run_shows_old_new_and_final_cleaned_with_missing_marked(self):
        with tempfile.TemporaryDirectory() as name:
            tmp = Path(name)
            outputs, photos = tmp / "outputs", tmp / "inputs" / "photos"
            root = outputs / "prompt_compare"
            old_labeled, old_defs = outputs / "label_compare" / "labeled", outputs / "defs_v2"
            save(old_labeled / "shoe_a-1" / CLEANED)
            save(root / "new" / "shoe_a-1" / CLEANED)
            save(root / "final" / "shoe_a-1" / CLEANED)
            save(root / "final" / "shoe_a-2" / CLEANED)               # 최종만 있는 회차
            save(old_labeled / "shoe_a-2" / CLEANED)                 # 새 쪽이 아직 없는 회차
            save(old_defs / "defs-01-1" / CLEANED)                    # defs는 defs_v2에서 가져온다
            for view in ("lateral", "medial", "heel", "top"):
                save(photos / "shoe_a" / f"{view}.png")

            path = make_prompt_compare.write_compare(root, old_labeled, old_defs, photos)

            self.assertEqual(path, root / "index.html")
            page = path.read_text(encoding="utf-8")
            self.assertEqual(page.count("<section"), 2)
            for src in (f"../label_compare/labeled/shoe_a-1/{CLEANED}", f"new/shoe_a-1/{CLEANED}",
                        f"final/shoe_a-1/{CLEANED}", f"final/shoe_a-2/{CLEANED}",
                        f"../label_compare/labeled/shoe_a-2/{CLEANED}", f"../defs_v2/defs-01-1/{CLEANED}",
                        "../../inputs/photos/shoe_a/top.png"):
                self.assertIn(f'src="{src}"', page)
            # shoe_a-2의 왼쪽 신발 프롬프트, defs-01-1의 왼쪽 신발·최종 프롬프트
            self.assertEqual(page.count("없음"), 3)
            for title in ("이전 프롬프트", "왼쪽 신발 프롬프트", "최종 프롬프트"):
                self.assertIn(title, page)
            self.assertNotIn("http", page)


if __name__ == "__main__":
    unittest.main()
