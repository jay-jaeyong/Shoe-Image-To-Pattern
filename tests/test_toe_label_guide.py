"""실험 5의 라벨 틀 테스트 (R63). 실제 틀은 gitignore라 같은 모양의 작은 틀로 본다."""

import unittest

from PIL import Image, ImageChops, ImageDraw

from scripts import mark_guideline_margin as current
from scripts.experiments.direct_color_pattern import make_toe_guide

# 위가 넓고 아래 가운데에 V자 틈(꼭짓점 (150, 270))이 있는 외곽선, 아래 여백 70px
OUTLINE = [(50, 50), (250, 50), (250, 250), (170, 330), (150, 270), (130, 330), (50, 250)]


def frame() -> Image.Image:
    im = Image.new("RGB", (300, 400), (255, 255, 255))
    ImageDraw.Draw(im).line(OUTLINE + [OUTLINE[0]], fill=(0, 0, 0), width=3, joint="curve")
    return im


def outside_region(im: Image.Image) -> Image.Image:
    """외곽선 밖(캔버스 모서리와 이어진 흰 자리)만 255인 마스크."""
    mask = im.convert("L").point(lambda v: 0 if v < current.DARK else 128)
    ImageDraw.floodfill(mask, (0, 0), 255)
    return mask.point(lambda v: 255 if v == 255 else 0)


class ToeLabelGuideTest(unittest.TestCase):
    def setUp(self):
        self.font = current.load_font(current.FONT_SIZE)
        self.guide = frame()
        self.labelled, self.info = make_toe_guide.add_toe_label(self.guide, self.font)

    def test_the_apex_of_the_toe_v_gap_is_found(self):
        x, y = self.info["apex"]
        self.assertEqual(x, 150)
        self.assertTrue(268 <= y <= 274, y)

    def test_pixels_outside_the_label_and_leader_are_unchanged(self):
        box = self.info["box"]
        diff = ImageChops.difference(self.guide, self.labelled).convert("L")
        ImageDraw.Draw(diff).rectangle(box, fill=0)
        self.assertIsNone(diff.getbbox())
        changed = ImageChops.difference(self.guide, self.labelled).getbbox()
        self.assertIsNotNone(changed)
        self.assertGreater(changed[1], 270)          # 꼭짓점 아래에서만 바뀐다

    def test_label_sits_in_the_bottom_margin(self):
        tx, ty = self.info["text_center"]
        self.assertEqual(tx, 150)
        self.assertGreater(ty - current.FONT_SIZE // 2, 330)   # 외곽 맨 아래(330) 밑
        self.assertLess(ty + current.FONT_SIZE // 2, 400)

    def test_leader_points_up_to_the_apex_and_stays_outside_the_pattern(self):
        x, top, bottom = self.info["leader"]
        self.assertEqual(x, 150)
        apex_y = self.info["apex"][1]
        self.assertTrue(apex_y + current.LEADER_GAP <= top < apex_y + 40, (apex_y, top))
        self.assertLess(bottom, self.info["text_center"][1])
        outside = outside_region(self.guide).load()
        dark = self.guide.convert("L").load()
        drawn = self.labelled.load()
        leader_pixels = [(px, y) for y in range(top, bottom + 1) for px in range(x - 2, x + 3)
                         if drawn[px, y] != self.guide.getpixel((px, y))]
        self.assertTrue(leader_pixels)
        for px, y in leader_pixels:
            self.assertEqual(drawn[px, y], current.LEADER)
            self.assertEqual(outside[px, y], 255)            # 패턴 안으로 들어가지 않는다
            self.assertGreaterEqual(dark[px, y], current.DARK)   # 외곽선을 덮지 않는다
        # 지시선 끝과 외곽선 사이 간격은 절개면 지시선과 같다
        near = [(a, b) for b in range(top - current.LEADER_GAP + 1, top + 1)
                for a in range(x - current.LEADER_GAP + 1, x + current.LEADER_GAP)
                if dark[a, b] < current.DARK]
        self.assertEqual(near, [])


if __name__ == "__main__":
    unittest.main()
