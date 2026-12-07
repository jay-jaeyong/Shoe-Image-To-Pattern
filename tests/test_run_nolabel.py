"""라벨 없는 틀 비교 실행기 테스트. 세션은 가짜다."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageChops, ImageDraw

from scripts.experiments.direct_color_pattern import prompt_variants
from scripts.experiments.direct_color_pattern import run_nolabel
from services import engine
from services.color_pattern import photo_input
from services.color_pattern_direct import service as direct
from tests.golden_parts import describe_part
from tests.test_color_pattern_direct import ConfigRecordingClient


class RunNoLabelTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.photos = self.tmp / "photos"
        for shoe in ("shoe_b", "shoe_a"):
            for view in ("lateral", "medial", "heel", "top", "front"):
                (self.photos / shoe).mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (4, 4)).save(self.photos / shoe / f"{view}.png")
        self.guide = self.tmp / "nolabel.png"
        Image.new("RGB", (4, 6)).save(self.guide)
        self.out = self.tmp / "nolabel"
        self.sessions = []

    def _fake(self, responses):
        pending = list(responses)

        def new_session(model):
            client = ConfigRecordingClient([pending.pop(0)])
            self.sessions.append((model, client))
            return client
        return new_session

    def _image(self):
        im = Image.new("RGB", (40, 60), (255, 255, 255))
        ImageDraw.Draw(im).rectangle((2, 2, 8, 8), fill=(0, 0, 0))   # 배경의 라벨 같은 자국 (지우지 않는다)
        return im

    def _rows(self):
        return [json.loads(line) for line in (self.out / "runs.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_every_shoe_gets_two_runs_sent_like_production_without_cleanup(self):
        with patch.object(engine, "new_session", self._fake([engine.StepResponse(images=[self._image()])] * 4)):
            paths = run_nolabel.run_nolabel(self.photos, self.guide, self.out)
        self.assertEqual(paths, [self.out / f"{shoe}-{n}" / "raw.png"
                                 for shoe in ("shoe_a", "shoe_b") for n in (1, 2)])
        self.assertIsNone(ImageChops.difference(Image.open(paths[0]).convert("RGB"), self._image()).getbbox())
        model, client = self.sessions[0]
        self.assertEqual(model, direct.MODEL)
        self.assertEqual(client.configs[0].max_output_tokens, 16384)
        expected = photo_input.build_four_view_parts(
            photo_input.find_views(self.photos / "shoe_a"), self.guide, prompt_variants.NOLABEL_PROMPT)
        self.assertEqual(client.calls[0]["parts"], [describe_part(p) for p in expected])
        rows = self._rows()
        self.assertEqual([(r["shoe"], r["run"], r["status"]) for r in rows],
                         [("shoe_a", 1, "ok"), ("shoe_a", 2, "ok"), ("shoe_b", 1, "ok"), ("shoe_b", 2, "ok")])
        self.assertEqual(set(rows[0]["input_hashes"]), {"lateral", "medial", "heel", "top", "guide", "prompt"})
        self.assertEqual(set(rows[0]["attempts"][0]), {"finish_reason", "images", "usage", "seconds"})

    def test_empty_responses_are_retried_twice_in_new_sessions_and_recorded(self):
        empty = engine.StepResponse(images=[], finish_reason="IMAGE_SAFETY")
        responses = [empty, empty, engine.StepResponse(images=[self._image()])] + [empty] * 3
        with patch.object(engine, "new_session", self._fake(responses)):
            paths = run_nolabel.run_nolabel(self.photos, self.guide, self.out, shoes=["shoe_a"])
        self.assertEqual(paths, [self.out / "shoe_a-1" / "raw.png"])
        rows = self._rows()
        self.assertEqual([(r["run"], r["status"], len(r["attempts"])) for r in rows],
                         [(1, "ok", 3), (2, "no_image", 3)])
        self.assertEqual(rows[0]["attempts"][0]["finish_reason"], "IMAGE_SAFETY")

    def test_existing_pngs_are_skipped_on_rerun(self):
        (self.out / "shoe_a-1").mkdir(parents=True)
        Image.new("RGB", (4, 6)).save(self.out / "shoe_a-1" / "raw.png")
        with patch.object(engine, "new_session", self._fake([engine.StepResponse(images=[self._image()])])):
            run_nolabel.run_nolabel(self.photos, self.guide, self.out, shoes=["shoe_a"])
        self.assertEqual(len(self.sessions), 1)
        self.assertEqual([r["run"] for r in self._rows()], [2])

    def test_a_shoe_missing_a_view_stops_before_any_api_call(self):
        (self.photos / "shoe_b" / "top.png").unlink()
        with patch.object(engine, "new_session", side_effect=AssertionError("API 호출 전에 실패해야 한다")):
            with self.assertRaises(photo_input.MissingViewsError):
                run_nolabel.run_nolabel(self.photos, self.guide, self.out)


if __name__ == "__main__":
    unittest.main()
