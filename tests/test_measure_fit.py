"""적합도 측정 도구 테스트. 합성 이미지를 쓴다."""

import unittest

from PIL import Image, ImageDraw

from scripts.experiments.direct_color_pattern import measure_fit

W, H = measure_fit.SIZE
BOX = (100, 150, 324, 480)


def silhouette() -> Image.Image:
    mask = Image.new("L", measure_fit.SIZE, 0)
    ImageDraw.Draw(mask).rectangle(BOX, fill=255)
    return mask


def pattern(box) -> Image.Image:
    image = Image.new("RGB", measure_fit.SIZE, "white")
    ImageDraw.Draw(image).rectangle(box, fill=(40, 60, 160))
    return image


class MeasureFitTest(unittest.TestCase):
    def test_pattern_exactly_on_the_silhouette_does_not_overflow(self):
        fit = measure_fit.measure(pattern(BOX), silhouette())
        self.assertLess(fit.overflow, 1)
        self.assertFalse(fit.overflowed)
        self.assertAlmostEqual(fit.wr, 1.0, delta=0.02)
        self.assertAlmostEqual(fit.hr, 1.0, delta=0.02)
        self.assertGreater(fit.fill, 98)

    def test_scaled_up_pattern_overflows(self):
        fit = measure_fit.measure(pattern((60, 100, 364, 530)), silhouette())
        self.assertGreater(fit.overflow, measure_fit.OVERFLOW_LIMIT)
        self.assertTrue(fit.overflowed)
        self.assertGreater(fit.wr, 1.2)

    def test_blank_image_has_no_fit(self):
        self.assertIsNone(measure_fit.measure(Image.new("RGB", measure_fit.SIZE, "white"), silhouette()))


if __name__ == "__main__":
    unittest.main()
