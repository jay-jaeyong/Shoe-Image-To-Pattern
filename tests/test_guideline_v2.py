"""기본 틀(v2) 만드는 스크립트 테스트 (R3). 실제 원본은 gitignore라 같은 크기의 사각 틀로 본다."""

import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from scripts import make_guideline_v2 as v2
from scripts import mark_guideline_margin as current

# 실제 원본의 그림 영역과 가로 폭이 같은 사각 외곽선 (원본 좌표). 위쪽 변의 세 구간 경계
# V2_TOP_JOINS(1358, 1918)가 이 폭 안에 든다.
OUTLINE = (100, 100, 2871, 4478)
NOISE = (1500, 2000)   # 외곽 안의 옅은 잔흔 (밝기 252)


def source(path: Path) -> None:
    im = Image.new("RGB", (3000, 4600), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    draw.rectangle(OUTLINE, outline=(0, 0, 0), width=6)
    draw.rectangle((NOISE[0], NOISE[1], NOISE[0] + 30, NOISE[1] + 30), fill=(252, 252, 252))
    im.save(path)


def dark_in(im: Image.Image, box) -> bool:
    return im.crop(box).convert("L").point(lambda v: 255 if v < current.DARK else 0).getbbox() is not None


class MakeGuidelineV2Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        path = Path(cls._tmp.name) / "guideline_v2.png"
        source(path)
        cls.canvas, cls.scale, cls.margins = v2.make_v2(current.load_font(current.FONT_SIZE), path)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_frame_is_2x3_with_215px_side_margins(self):
        self.assertEqual(self.canvas.size, (1468, 2202))
        self.assertEqual((self.margins[0], self.margins[2]), (215, 215))
        self.assertAlmostEqual(self.scale, (1468 - 2 * 215) / (OUTLINE[2] - OUTLINE[0] + 1), places=6)

    def test_side_labels_sit_in_the_left_and_right_margins(self):
        self.assertTrue(dark_in(self.canvas, (0, 0, 120, 2202)))            # 왼쪽 = medial
        self.assertTrue(dark_in(self.canvas, (1468 - 120, 0, 1468, 2202)))  # 오른쪽 = lateral

    def test_two_cut_labels_sit_above_the_left_and_right_parts_of_the_top_edge(self):
        top = self.margins[1]
        mid = 1468 // 2
        self.assertTrue(dark_in(self.canvas, (215, 0, mid - 100, top - 2)))
        self.assertTrue(dark_in(self.canvas, (mid + 100, 0, 1468 - 215, top - 2)))
        self.assertFalse(dark_in(self.canvas, (mid - 60, 0, mid + 60, top - 2)))   # 가운데 구간엔 없다

    def test_faint_residue_in_the_source_is_whitened(self):
        x = self.margins[0] + round((NOISE[0] - OUTLINE[0]) * self.scale)
        y = self.margins[1] + round((NOISE[1] - OUTLINE[1]) * self.scale)
        spot = self.canvas.crop((x - 20, y - 20, x + 30, y + 30))
        self.assertEqual(spot.convert("L").getextrema(), (255, 255))


class GuidelineV2ChecksTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_a_one_level_change_in_one_channel_counts_as_changed(self):
        a = Image.new("RGB", (5, 5), (255, 255, 255))
        b = a.copy()
        b.putpixel((2, 2), (254, 255, 255))
        self.assertEqual(v2._changed(a, b, []), 1)
        self.assertEqual(v2._changed(a, b, [(0, 0, 4, 4)]), 0)

    def _main_fails(self, argv):
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            v2.main(argv)
        self.assertNotEqual(ctx.exception.code, 0)

    def test_out_must_not_be_the_source(self):
        src = self.tmp / "guideline_v2.png"
        source(src)
        before = src.read_bytes()
        self._main_fails(["--source", str(src), "--out", str(self.tmp / "." / "guideline_v2.png")])
        self.assertEqual(src.read_bytes(), before)

    def test_out_must_be_a_png(self):
        src = self.tmp / "guideline_v2.png"
        source(src)
        self._main_fails(["--source", str(src), "--out", str(self.tmp / "frame.jpg")])
        self.assertFalse((self.tmp / "frame.jpg").exists())

    def test_out_must_not_be_a_hard_link_to_the_source(self):
        import os
        src = self.tmp / "guideline_v2.png"
        source(src)
        before = src.read_bytes()
        os.link(src, self.tmp / "linked.png")
        self._main_fails(["--source", str(src), "--out", str(self.tmp / "linked.png")])
        self.assertEqual(src.read_bytes(), before)

    def test_the_required_font_is_missing_so_nothing_is_saved(self):
        """같은 픽셀의 틀은 AppleSDGothicNeo로만 나온다. 다른 글꼴로 조용히 바꾸지 않는다."""
        from unittest.mock import patch
        src = self.tmp / "guideline_v2.png"
        source(src)
        out = self.tmp / "frame.png"
        with patch.object(v2, "REQUIRED_FONT", str(self.tmp / "no_such_font.ttc")):
            self._main_fails(["--source", str(src), "--out", str(out)])
        self.assertFalse(out.exists())

    def test_the_required_font_is_apple_sd_gothic_neo(self):
        self.assertEqual(v2.REQUIRED_FONT, "/System/Library/Fonts/AppleSDGothicNeo.ttc")

    def test_a_row_without_an_outline_fails_clearly(self):
        with self.assertRaises(ValueError) as ctx:
            v2._outline_x(Image.new("RGB", (400, 600), (255, 255, 255)), 300)
        self.assertIn("300", str(ctx.exception))

    def test_a_drawing_too_tall_for_the_label_margin_fails_clearly(self):
        tall = self.tmp / "tall.png"
        im = Image.new("RGB", (3000, 4600), (255, 255, 255))
        ImageDraw.Draw(im).rectangle((100, 100, 1500, 4500), outline=(0, 0, 0), width=6)
        im.save(tall)
        with self.assertRaises(ValueError) as ctx:
            v2.make_v2(current.load_font(current.FONT_SIZE), tall)
        self.assertIn("여백", str(ctx.exception))

    def test_a_source_without_an_outline_fails_clearly(self):
        blank = self.tmp / "blank.png"
        Image.new("RGB", (50, 50), (255, 255, 255)).save(blank)
        with self.assertRaises(ValueError) as ctx:
            v2.make_v2(current.load_font(current.FONT_SIZE), blank)
        self.assertIn("외곽선", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
