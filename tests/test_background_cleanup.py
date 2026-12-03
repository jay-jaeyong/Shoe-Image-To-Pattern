"""배경 정리 테스트 (R8). 실제 출력은 gitignore라 작은 합성 이미지로 본다.

캔버스 400x600(240,000픽셀)에서 0.5%는 1,200픽셀이다.
"""

import unittest

from PIL import Image, ImageChops, ImageDraw

from services.color_pattern_direct.background_cleanup import (
    clean_background, erase_thin_lines, template_silhouette,
)

WHITE = (255, 255, 255)
BODY = (100, 150, 300, 450)         # 패턴 본체 (파란 사각형)
HOLE = (60, 220, 90, 260)           # 본체 안의 흰 구멍
GLYPH = (20, 20, 34, 40)            # 떨어진 라벨 글자 (검정, 15x21 = 315픽셀)
LEADER = ((340, 200), (380, 200))   # 떨어진 회색 지시선
COLORED = (350, 20, 364, 40)        # 떨어진 유채색 덩어리
BIG = (330, 500, 375, 545)          # 떨어진 큰 무채색 덩어리 (46x46 = 2,116픽셀)
MARK = (80, 200, 87, 212)           # 본체 가장자리 바로 밖(13~20픽셀)의 어두운 자국. 흰 원단의 구멍 같은 것
RED_NEAR = (36, 20, 40, 40)         # 지울 글자에서 흰 픽셀 한 칸 떨어진 빨간 자국 (남아야 한다)
RED, CYAN = (150, 520, 164, 540), (165, 520, 179, 540)   # 붙은 빨강·청록. 평균은 회색 (100, 100, 100)


def canvas() -> Image.Image:
    im = Image.new("RGB", (400, 600), WHITE)
    draw = ImageDraw.Draw(im)
    draw.rectangle(BODY, fill=(40, 80, 200))
    draw.rectangle((BODY[0] + HOLE[0], BODY[1] + HOLE[1], BODY[0] + HOLE[2], BODY[1] + HOLE[3]), fill=WHITE)
    draw.rectangle((BODY[0] + 70, BODY[1] + 235, BODY[0] + 75, BODY[1] + 240), fill=(30, 30, 30))  # 구멍 안 점
    draw.rectangle(GLYPH, fill=(0, 0, 0))
    draw.line(LEADER, fill=(150, 150, 150), width=2)
    draw.line([(BODY[2], 300), (BODY[2] + 40, 300)], fill=(150, 150, 150), width=2)       # 본체에 붙은 선
    draw.rectangle(COLORED, fill=(220, 30, 30))
    draw.rectangle(BIG, fill=(60, 60, 60))
    draw.rectangle(MARK, fill=(20, 20, 20))
    draw.rectangle(RED_NEAR, fill=(220, 30, 30))
    draw.rectangle(RED, fill=(200, 0, 0))
    draw.rectangle(CYAN, fill=(0, 200, 200))
    return im


def guide(size=(400, 600)) -> Image.Image:
    """BODY 자리에 외곽선이 있는 틀. 여백에는 틀 자신의 라벨 글자와 회색 지시선이 있다."""
    im = Image.new("RGB", size, WHITE)
    draw = ImageDraw.Draw(im)
    draw.rectangle(BODY, outline=(0, 0, 0), width=3)
    draw.rectangle((20, 280, 30, 300), fill=(0, 0, 0))
    draw.line([(32, 290), (90, 290)], fill=(150, 150, 150), width=2)
    return im


def changed(a: Image.Image, b: Image.Image, box) -> bool:
    return ImageChops.difference(a.crop(box), b.crop(box)).getbbox() is not None


class CleanBackgroundTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = canvas()
        cls.result = clean_background(cls.before, guide())

    def test_separated_gray_glyph_and_leader_become_white(self):
        after = self.result.cleaned
        self.assertEqual(after.crop(GLYPH).convert("L").getextrema(), (255, 255))
        (x0, y), (x1, _) = LEADER
        self.assertEqual(after.crop((x0, y - 3, x1 + 1, y + 4)).convert("L").getextrema(), (255, 255))

    def test_removed_blobs_are_reported_with_position_area_and_colour(self):
        boxes = sorted(tuple(blob["bbox"]) for blob in self.result.removed)
        self.assertEqual(len(boxes), 2)
        self.assertEqual(boxes[0], (20, 20, 35, 41))          # 글자 (오른쪽·아래는 열린 경계)
        self.assertEqual((boxes[1][0], boxes[1][2]), (340, 381))   # 지시선 x 340~380
        self.assertTrue(198 <= boxes[1][1] and boxes[1][3] <= 203, boxes[1])
        glyph = min(self.result.removed, key=lambda blob: blob["bbox"])
        self.assertEqual(glyph["area"], 15 * 21)
        self.assertEqual({blob["kind"] for blob in self.result.removed}, {"blob"})
        self.assertEqual(tuple(glyph["mean_color"]), (0, 0, 0))

    def test_coloured_big_and_attached_blobs_are_left_alone(self):
        after = self.result.cleaned
        self.assertFalse(changed(self.before, after, COLORED))
        self.assertFalse(changed(self.before, after, BIG))
        self.assertFalse(changed(self.before, after, (BODY[2], 290, BODY[2] + 45, 310)))

    def test_the_erase_fringe_never_paints_a_neighbouring_kept_blob(self):
        self.assertFalse(changed(self.before, self.result.cleaned, (RED_NEAR[0], RED_NEAR[1],
                                                                    RED_NEAR[2] + 1, RED_NEAR[3] + 1)))

    def test_a_chromatic_blob_whose_mean_colour_is_gray_is_left_alone(self):
        """채도는 평균색이 아니라 픽셀마다 본다. 빨강+청록의 평균은 회색이지만 유채색이다."""
        self.assertFalse(changed(self.before, self.result.cleaned, (RED[0], RED[1], CYAN[2] + 1, CYAN[3] + 1)))

    def test_a_dark_mark_hugging_the_pattern_edge_is_left_alone(self):
        """흰 원단은 배경과 구별되지 않는다. 그 위의 구멍·자국은 본체 바로 옆에만 있으므로 남긴다."""
        self.assertFalse(changed(self.before, self.result.cleaned, MARK))

    def test_pattern_body_size_and_framing_are_unchanged(self):
        after = self.result.cleaned
        self.assertEqual(after.size, self.before.size)
        self.assertFalse(changed(self.before, after, (BODY[0] - 3, BODY[1] - 3, BODY[2] + 4, BODY[3] + 4)))

    def test_a_dark_speck_inside_the_pattern_is_not_background(self):
        self.assertFalse(changed(self.before, self.result.cleaned,
                                 (BODY[0] + HOLE[0], BODY[1] + HOLE[1], BODY[0] + HOLE[2], BODY[1] + HOLE[3])))

    def test_an_image_without_a_pattern_body_is_returned_unchanged(self):
        blank = Image.new("RGB", (100, 150), WHITE)
        ImageDraw.Draw(blank).rectangle((10, 10, 15, 20), fill=(0, 0, 0))
        result = clean_background(blank, guide((100, 150)))
        self.assertEqual(result.removed, [])
        self.assertIsNone(ImageChops.difference(blank, result.cleaned).getbbox())


class GrayBackgroundTest(unittest.TestCase):
    """모델 결과의 배경은 순백이 아니라 옅은 회색일 때가 많다. 지운 자리는 주변 배경색으로 채운다."""

    BACKGROUND = (240, 239, 243)

    def test_erased_label_and_its_fringe_take_the_local_background_colour(self):
        before = Image.new("RGB", (400, 600), self.BACKGROUND)
        draw = ImageDraw.Draw(before)
        draw.rectangle(BODY, fill=(40, 80, 200))
        draw.rectangle(GLYPH, fill=(0, 0, 0))
        draw.rectangle((GLYPH[0] - 1, GLYPH[1] - 1, GLYPH[2] + 1, GLYPH[3] + 1), outline=(237, 236, 240))  # 옅은 둘레
        result = clean_background(before, guide())
        self.assertEqual(len(result.removed), 1)
        patch = result.cleaned.crop((GLYPH[0] - 3, GLYPH[1] - 3, GLYPH[2] + 4, GLYPH[3] + 4))
        for band, want in zip(patch.split(), self.BACKGROUND):
            low, high = band.getextrema()
            self.assertTrue(want - 2 <= low and high <= want + 2, (band.getextrema(), want))
        self.assertEqual(tuple(result.removed[0]["fill_color"]), self.BACKGROUND)


class TemplateProtectionTest(unittest.TestCase):
    """흰 원단은 배경과 구별되지 않는다. 틀 안쪽(과 그 둘레)의 자국은 패턴 일부로 보고 남긴다."""

    def setUp(self):
        self.before = Image.new("RGB", (400, 600), WHITE)
        draw = ImageDraw.Draw(self.before)
        draw.rectangle((BODY[0], 260, BODY[2], BODY[3]), fill=(40, 80, 200))   # 아래쪽만 색 원단
        draw.rectangle((BODY[0], BODY[1], BODY[2], 259), fill=(250, 250, 250))  # 위쪽은 흰 원단
        draw.rectangle((190, 185, 199, 194), fill=(0, 0, 0))                    # 흰 원단 위 작은 로고
        draw.rectangle(GLYPH, fill=(0, 0, 0))                                   # 여백의 라벨

    def test_a_dark_mark_on_white_fabric_inside_the_template_is_kept(self):
        result = clean_background(self.before, guide())
        self.assertFalse(changed(self.before, result.cleaned, (190, 185, 200, 195)))

    def test_a_label_in_the_margin_is_still_removed(self):
        result = clean_background(self.before, guide())
        self.assertEqual([tuple(b["bbox"]) for b in result.removed], [(20, 20, 35, 41)])

    def test_a_mark_just_outside_a_shifted_template_but_within_the_margin_is_kept(self):
        """모델 결과의 프레이밍이 틀과 조금 어긋나도, 틀 둘레 여백 안에만 있는 자국은 남긴다."""
        ImageDraw.Draw(self.before).rectangle((BODY[2] + 4, 200, BODY[2] + 8, 204), fill=(0, 0, 0))
        result = clean_background(self.before, guide())
        self.assertFalse(changed(self.before, result.cleaned, (BODY[2] + 4, 200, BODY[2] + 9, 205)))

    def test_the_guide_is_scaled_to_the_output_size(self):
        result = clean_background(self.before, guide().resize((200, 300), Image.NEAREST))
        self.assertFalse(changed(self.before, result.cleaned, (190, 185, 200, 195)))
        self.assertEqual(len(result.removed), 1)


class SilhouetteEdgeTest(unittest.TestCase):
    def test_the_erase_fringe_never_paints_pale_fabric_inside_the_template(self):
        """지시선이 외곽선 한 픽셀 앞에서 끝나고 바로 안쪽이 흰 원단이어도, 둘레 칠하기는 틀 안을 건드리지 않는다."""
        before = Image.new("RGB", (400, 600), WHITE)
        draw = ImageDraw.Draw(before)
        draw.rectangle((141, BODY[1], BODY[2], BODY[3]), fill=(40, 80, 200))   # 색 원단
        draw.rectangle((BODY[0], 280, 140, 320), fill=(248, 248, 248))         # 틀 안 왼쪽 가장자리의 흰 원단
        draw.line([(45, 300), (BODY[0] - 1, 300)], fill=(150, 150, 150), width=2)   # 외곽선 1픽셀 앞에서 끝
        result = clean_background(before, guide())
        self.assertEqual(len(result.removed), 1)
        self.assertFalse(changed(before, result.cleaned, (BODY[0], 280, 141, 321)))
        self.assertEqual(result.cleaned.crop((50, 298, 90, 302)).convert("L").getextrema(), (255, 255))

    def test_a_diagonal_outline_seals_its_interior(self):
        """8방향으로 이어진 대각선 외곽선이어도 안쪽은 실루엣이다 (바깥은 4방향으로만 채운다)."""
        frame = Image.new("RGB", (400, 600), WHITE)
        ImageDraw.Draw(frame).polygon([(200, 100), (350, 300), (200, 500), (50, 300)], outline=(0, 0, 0))
        silhouette = template_silhouette(frame, frame.size)
        self.assertEqual(silhouette.getpixel((200, 300)), 255)
        self.assertEqual(silhouette.getpixel((10, 10)), 0)

    def test_the_protected_margin_is_at_least_three_percent_of_the_width(self):
        """폭 500의 3%는 15픽셀이다. 실루엣에서 13~14픽셀 떨어진 자국은 보호된다."""
        before = Image.new("RGB", (500, 600), WHITE)
        draw = ImageDraw.Draw(before)
        draw.rectangle((100, 150, 200, 450), fill=(40, 80, 200))       # 색 원단
        draw.rectangle((201, 150, 303, 450), fill=(250, 250, 250))     # 흰 원단 (실루엣 오른쪽 끝 x=303)
        draw.rectangle((316, 200, 317, 204), fill=(0, 0, 0))           # 실루엣에서 13~14픽셀
        draw.rectangle(GLYPH, fill=(0, 0, 0))
        frame = Image.new("RGB", (500, 600), WHITE)
        ImageDraw.Draw(frame).rectangle((100, 150, 303, 450), outline=(0, 0, 0), width=3)
        result = clean_background(before, frame)
        self.assertFalse(changed(before, result.cleaned, (316, 200, 318, 205)))
        self.assertEqual([tuple(b["bbox"]) for b in result.removed], [(20, 20, 35, 41)])


class ThinLineTest(unittest.TestCase):
    """본체에 붙은 가는 지시선은 지우되, 틀 밖으로 삐져나온 두꺼운 원단은 남긴다."""

    LINE = (301, 299, 380, 300)          # 본체 오른쪽 가장자리에 붙은 2픽셀 회색 선
    OVERFLOW = (290, 350, 340, 380)      # 틀 밖으로 40픽셀 삐져나온 두꺼운 원단 (30픽셀 높이)

    def canvas(self, with_line=True) -> Image.Image:
        im = Image.new("RGB", (400, 600), WHITE)
        draw = ImageDraw.Draw(im)
        draw.rectangle(BODY, fill=(40, 80, 200))
        draw.rectangle(self.OVERFLOW, fill=(40, 80, 200))
        if with_line:
            draw.rectangle(self.LINE, fill=(120, 120, 120))
        return im

    def guide(self) -> Image.Image:
        im = Image.new("RGB", (400, 600), WHITE)
        ImageDraw.Draw(im).rectangle(BODY, outline=(0, 0, 0), width=3)
        return im

    def test_line_touching_the_pattern_is_erased_but_body_and_thick_overflow_stay(self):
        before = self.canvas()
        after, removed = erase_thin_lines(before, self.guide())
        line = self.LINE
        self.assertEqual(after.crop((line[0], line[1] - 3, line[2] + 1, line[3] + 4)).convert("L").getextrema(),
                         (255, 255))
        self.assertFalse(changed(before, after, BODY))
        self.assertFalse(changed(before, after, self.OVERFLOW))
        self.assertEqual(len(removed), 1)
        self.assertEqual(removed[0]["kind"], "thin_line")

    def test_nothing_changes_without_a_line(self):
        before = self.canvas(with_line=False)
        after, removed = erase_thin_lines(before, self.guide())
        self.assertFalse(changed(before, after, (0, 0, 400, 600)))
        self.assertEqual(removed, [])

    def test_clean_background_erases_the_attached_line_and_records_it(self):
        before = self.canvas()
        result = clean_background(before, self.guide())
        self.assertEqual(result.cleaned.crop((self.LINE[0] + 30, 296, self.LINE[2] + 1, 304)).convert("L").getextrema(),
                         (255, 255))
        self.assertFalse(changed(before, result.cleaned, BODY))
        self.assertEqual([blob["kind"] for blob in result.removed], ["thin_line"])
        self.assertEqual(tuple(result.removed[0]["fill_color"]), WHITE)


class InputHandlingTest(unittest.TestCase):
    def test_a_light_gray_speck_like_fabric_texture_is_kept(self):
        """틀의 라벨은 검은 글자(0)와 회색 지시선(150)이다. 그보다 옅은 점(흰 메쉬의 무늬 등)은 남긴다."""
        before = Image.new("RGB", (400, 600), WHITE)
        draw = ImageDraw.Draw(before)
        draw.rectangle(BODY, fill=(40, 80, 200))
        draw.rectangle((20, 20, 21, 21), fill=(198, 198, 198))
        self.assertEqual(clean_background(before, guide()).removed, [])

    def test_a_uniform_gray_background_still_separates_the_label(self):
        """배경 밝기는 캔버스 가장자리에서 잰다. 고정 기준(235)보다 어두운 234 배경이어도 된다."""
        before = Image.new("RGB", (400, 600), (234, 234, 234))
        draw = ImageDraw.Draw(before)
        draw.rectangle(BODY, fill=(40, 80, 200))
        draw.rectangle(GLYPH, fill=(0, 0, 0))
        result = clean_background(before, guide())
        self.assertEqual([tuple(b["bbox"]) for b in result.removed], [(20, 20, 35, 41)])
        self.assertEqual(result.cleaned.crop(GLYPH).getextrema(), ((234, 234),) * 3)

    def test_transparency_is_flattened_onto_white_first(self):
        before = Image.new("RGBA", (400, 600), (0, 0, 0, 0))
        draw = ImageDraw.Draw(before)
        draw.rectangle(BODY, fill=(40, 80, 200, 255))
        draw.rectangle(GLYPH, fill=(0, 0, 0, 255))
        result = clean_background(before, guide())
        self.assertEqual([tuple(b["bbox"]) for b in result.removed], [(20, 20, 35, 41)])
        self.assertEqual(result.cleaned.mode, "RGB")
        self.assertEqual(result.cleaned.getpixel((5, 5)), WHITE)

    def test_lightness_is_compared_without_rounding(self):
        """평균 밝기 185.25는 기준 185를 넘는다. 채널 평균을 반올림하면 185가 되어 지워지던 경계."""
        before = Image.new("RGB", (400, 600), WHITE)
        draw = ImageDraw.Draw(before)
        draw.rectangle(BODY, fill=(40, 80, 200))
        draw.rectangle((20, 20, 23, 23), fill=(185, 185, 185))   # 16픽셀
        before.putpixel((20, 20), (189, 189, 189))                  # 평균 185.25
        result = clean_background(before, guide())
        self.assertEqual(result.removed, [])


if __name__ == "__main__":
    unittest.main()
