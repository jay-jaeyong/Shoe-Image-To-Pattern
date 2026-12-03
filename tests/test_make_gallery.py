"""결과 갤러리 스크립트 테스트. 실제 outputs/inputs 대신 작은 합성 폴더를 쓴다."""

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts import make_gallery


class MakeGalleryTest(unittest.TestCase):
    def test_every_run_is_listed_under_its_shoe_with_raw_cleaned_and_photos(self):
        with tempfile.TemporaryDirectory() as name:
            tmp = Path(name)
            root, photos = tmp / "outputs" / "defs_v2", tmp / "inputs" / "photos"
            for run in ("defs-01-1", "defs-01-2", "defs-02-1"):
                folder = root / run / "color_pattern_direct"
                folder.mkdir(parents=True)
                for stem in ("raw", "generated"):
                    Image.new("RGB", (4, 6)).save(folder / f"step_1_direct_unfold_{stem}_01.png")
            for view in ("lateral", "medial", "heel", "top"):
                (photos / "defs-01").mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (4, 4)).save(photos / "defs-01" / f"{view}.png")

            path = make_gallery.write_gallery(root, photos)

            self.assertEqual(path, root / "gallery.html")
            page = path.read_text(encoding="utf-8")
            for run in ("defs-01-1", "defs-01-2", "defs-02-1"):
                self.assertIn(f'src="{run}/color_pattern_direct/step_1_direct_unfold_raw_01.png"', page)
                self.assertIn(f'src="{run}/color_pattern_direct/step_1_direct_unfold_generated_01.png"', page)
            self.assertEqual(page.count("<section"), 2)
            self.assertIn('src="../../inputs/photos/defs-01/lateral.png"', page)
            self.assertNotIn("http", page)


if __name__ == "__main__":
    unittest.main()
