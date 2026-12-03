"""실험 3 입력 조립 테스트 (R46). 운영 photo_input은 바꾸지 않는다(D9)."""

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts.experiments.direct_color_pattern import template_inputs
from services.color_pattern import photo_input


class TemplateInputsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.shoe = tmp / "photos" / "shoe"
        self.crops = tmp / "crops" / "shoe"
        self.shoe.mkdir(parents=True)
        self.crops.mkdir(parents=True)
        for i, view in enumerate(("lateral", "medial", "heel", "top", "front")):
            Image.new("RGB", (4, 4), (i * 30, 0, 0)).save(self.shoe / f"{view}.png")
        for i, name in enumerate(("heel_lateral", "heel_medial", "top")):
            Image.new("RGB", (5, 5), (0, i * 40 + 10, 0)).save(self.crops / f"{name}.png")
        self.guide = tmp / "guide.png"
        Image.new("RGB", (6, 9)).save(self.guide)

    def _photos(self, with_top):
        return template_inputs.template_photos(photo_input.resolve(self.shoe), self.crops, with_top)

    def test_order_and_labels_without_top(self):
        parts = template_inputs.build_parts(self._photos(False), self.guide, "PROMPT")
        texts = [p for p in parts if isinstance(p, str)]
        self.assertEqual(texts, [
            "[바깥쪽 측면(lateral)]", "[안쪽 측면(medial)]",
            "[뒤쪽에서 본 모습(heel)의 바깥쪽(lateral) 절반]", "[뒤쪽에서 본 모습(heel)의 안쪽(medial) 절반]",
            photo_input.GUIDE_LABEL, "PROMPT",
        ])
        images = [p for p in parts if not isinstance(p, str)]
        # 원본 heel·top·front 사진은 들어가지 않고, heel은 자른 두 장이다.
        self.assertEqual([im.size for im in images], [(4, 4), (4, 4), (5, 5), (5, 5), (6, 9)])
        self.assertEqual(images[2].getpixel((0, 0)), (0, 10, 0))
        self.assertEqual(images[3].getpixel((0, 0)), (0, 50, 0))

    def test_top_condition_adds_the_cropped_top_before_the_guide(self):
        parts = template_inputs.build_parts(self._photos(True), self.guide, "PROMPT")
        texts = [p for p in parts if isinstance(p, str)]
        self.assertEqual(texts[4], "[위에서 본 모습(top)]")
        self.assertEqual(texts[5], photo_input.GUIDE_LABEL)
        top_image = parts[parts.index("[위에서 본 모습(top)]") + 1]
        self.assertEqual(top_image.getpixel((0, 0)), (0, 90, 0))   # 원본 top이 아니라 자른 top

    def test_input_names_are_stable_for_hashing(self):
        names = [template_inputs.input_name(label) for label, _ in self._photos(True)]
        self.assertEqual(names, ["lateral", "medial", "heel_lateral", "heel_medial", "top"])

    def test_a_missing_crop_fails_before_any_call(self):
        (self.crops / "top.png").unlink()
        self._photos(False)
        with self.assertRaises(FileNotFoundError):
            self._photos(True)


    def test_v2_inputs_are_side_heel_and_top_photos_as_resolved(self):
        """실험 4는 자른 사진 대신 inputs/photos의 heel·top을 그대로 쓴다 (R55)."""
        photos = template_inputs.side_heel_top_photos(photo_input.resolve(self.shoe))
        parts = template_inputs.build_parts(photos, self.guide, "PROMPT")
        texts = [p for p in parts if isinstance(p, str)]
        self.assertEqual(texts, ["[바깥쪽 측면(lateral)]", "[안쪽 측면(medial)]", "[뒤쪽에서 본 모습(heel)]",
                                 "[위에서 본 모습(top)]", photo_input.GUIDE_LABEL, "PROMPT"])
        self.assertEqual([p.name for _, p in photos], ["lateral.png", "medial.png", "heel.png", "top.png"])
        self.assertEqual([template_inputs.input_name(l) for l, _ in photos], ["lateral", "medial", "heel", "top"])
        (self.shoe / "top.png").unlink()
        with self.assertRaises(FileNotFoundError):
            template_inputs.side_heel_top_photos(photo_input.resolve(self.shoe))

if __name__ == "__main__":
    unittest.main()
