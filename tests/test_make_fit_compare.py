"""틀 맞춤 전후 비교 페이지 테스트. 합성 폴더를 쓴다."""

import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from scripts import make_fit_compare
from scripts.experiments.direct_color_pattern import measure_fit

CLEANED = measure_fit.CLEANED


def save(path: Path, image: Image.Image) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)


def result(box) -> Image.Image:
    image = Image.new("RGB", (212, 316), "white")
    ImageDraw.Draw(image).rectangle(box, fill=(40, 60, 160))
    return image


class MakeFitCompareTest(unittest.TestCase):
    def test_page_has_both_rows_overflow_caption_and_relative_paths(self):
        with tempfile.TemporaryDirectory() as name:
            tmp = Path(name)
            outputs, photos, guide = tmp / "outputs", tmp / "photos", tmp / "guide.png"
            outline = Image.new("RGB", (212, 316), "white")
            ImageDraw.Draw(outline).rectangle((50, 75, 160, 240), outline="black", width=4)
            save(guide, outline)
            save(photos / "shoe_a" / "lateral.png", Image.new("RGB", (800, 800)))
            save(outputs / "prompt_compare" / "final" / "shoe_a-1" / CLEANED, result((50, 75, 160, 240)))
            save(outputs / "prompt_compare" / "fit" / "shoe_a-1" / CLEANED, result((5, 10, 205, 300)))

            out, count = make_fit_compare.write_page(outputs, photos, guide, ("shoe_a",))
            page = out.read_text(encoding="utf-8")

            self.assertEqual(out, outputs / "prompt_compare" / "fit_compare.html")
            self.assertEqual(count, 2)
            self.assertIn("맞춤 수정 전 (최종 프롬프트)", page)
            self.assertIn("맞춤 수정 후", page)
            self.assertEqual(page.count("넘침</span>"), 1)          # 수정 후 한 장만 넘침
            self.assertIn('src="fit_assets/fit_shoe_a-1.jpg"', page)
            self.assertIn('href="fit/shoe_a-1/' + CLEANED + '"', page)
            self.assertNotIn(str(tmp), page)
            self.assertTrue((outputs / "prompt_compare" / "fit_assets" / "guide.png").is_file())
            self.assertLessEqual(max(Image.open(
                outputs / "prompt_compare" / "fit_assets" / "photo_shoe_a_lateral.jpg").size), 600)


if __name__ == "__main__":
    unittest.main()
