"""라벨 있는 틀/없는 틀 비교 페이지 테스트. 합성 폴더를 쓴다."""

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts import make_label_compare

RAW = "color_pattern_direct/step_1_direct_unfold_raw_01.png"
CLEANED = "color_pattern_direct/step_1_direct_unfold_generated_01.png"


def save(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (4, 6)).save(path)


class MakeLabelCompareTest(unittest.TestCase):
    def test_each_run_shows_labeled_raw_cleaned_and_nolabel_raw(self):
        with tempfile.TemporaryDirectory() as name:
            tmp = Path(name)
            outputs, photos = tmp / "outputs", tmp / "inputs" / "photos"
            root = outputs / "label_compare"
            save(root / "labeled" / "shoe_a-1" / RAW)
            save(root / "labeled" / "shoe_a-1" / CLEANED)
            save(root / "nolabel" / "shoe_a-1" / "raw.png")
            save(root / "nolabel" / "shoe_a-2" / "raw.png")          # 라벨 쪽이 아직 없는 회차
            save(outputs / "defs_v2" / "defs-01-1" / RAW)             # defs는 defs_v2에서 가져온다
            save(outputs / "defs_v2" / "defs-01-1" / CLEANED)
            for view in ("lateral", "medial", "heel", "top"):
                save(photos / "shoe_a" / f"{view}.png")

            path = make_label_compare.write_compare(root, outputs / "defs_v2", photos)

            self.assertEqual(path, root / "index.html")
            page = path.read_text(encoding="utf-8")
            self.assertEqual(page.count("<section"), 2)
            for src in (f"labeled/shoe_a-1/{RAW}", f"labeled/shoe_a-1/{CLEANED}", "nolabel/shoe_a-1/raw.png",
                        "nolabel/shoe_a-2/raw.png", f"../defs_v2/defs-01-1/{RAW}", f"../defs_v2/defs-01-1/{CLEANED}",
                        "../../inputs/photos/shoe_a/top.png"):
                self.assertIn(f'src="{src}"', page)
            self.assertEqual(page.count("없음"), 3)   # shoe_a-2의 라벨 두 장, defs-01-1의 라벨 없는 원본
            self.assertNotIn("http", page)


if __name__ == "__main__":
    unittest.main()
