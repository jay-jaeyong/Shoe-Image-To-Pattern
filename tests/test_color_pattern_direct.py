"""color_pattern_direct 서비스 테스트. 세션과 OpenAI 클라이언트는 가짜다."""

import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from services import engine, openai_images
from services.color_pattern import photo_input
from services.color_pattern.prompts import PATTERN_UNFOLD_PROMPT
from services.color_pattern_direct import service
from services.color_pattern_direct.prompts import DIRECT_UNFOLD_PROMPT
from tests.golden_parts import RecordingClient


class DirectPromptTest(unittest.TestCase):
    def test_prompt_never_mentions_the_survey(self):
        self.assertNotIn("명세서", DIRECT_UNFOLD_PROMPT)
        self.assertNotIn("Step 1", DIRECT_UNFOLD_PROMPT)

    def test_prompt_keeps_every_rule_key_in_order(self):
        self.assertEqual(list(json.loads(DIRECT_UNFOLD_PROMPT)),
                         list(json.loads(PATTERN_UNFOLD_PROMPT)))


class FakeImages:
    def __init__(self, data):
        self.data = data
        self.calls: list[dict] = []

    def edit(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(data=self.data, usage=None)


def png_b64() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (4, 6), "red").save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


class DirectServiceTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.shoe = self.tmp / "photos" / "shoe"
        self.shoe.mkdir(parents=True)
        for name in ("lateral.png", "medial.png", "heel.png", "top.png"):
            Image.new("RGB", (4, 4)).save(self.shoe / name)
        self.guide = self.tmp / "guideline_2x3.png"
        Image.new("RGB", (4, 6)).save(self.guide)

    def _run_google(self, responses):
        sessions = []

        def fake_new_session(model):
            client = RecordingClient(responses)
            sessions.append((model, client))
            return client

        out = engine.RunOutput(self.tmp / "outputs", "run1")
        with patch.object(service.engine, "new_session", fake_new_session):
            path = service.run(self.shoe, self.guide, out)
        return sessions, path

    def _run_openai(self, data):
        fake = FakeImages(data)
        out = engine.RunOutput(self.tmp / "outputs", "run1")
        with patch.object(openai_images, "_client", lambda: SimpleNamespace(images=fake)), \
             patch.object(service.engine, "new_session",
                          side_effect=AssertionError("OpenAI 경로는 Gemini 세션을 열지 않는다")):
            path = service.run(self.shoe, self.guide, out, provider="openai")
        return fake, path

    def test_google_makes_one_call_with_photos_guide_and_prompt_only(self):
        sessions, path = self._run_google(
            [engine.StepResponse(images=[Image.new("RGB", (4, 6))])])
        (model, client), = sessions
        self.assertEqual(model, "gemini-nano-banana-2.1")
        (call,) = client.calls
        texts = [p for p in call["parts"] if p["kind"] == "text"]
        self.assertEqual(len(call["parts"]), 9)
        self.assertEqual(texts[-1]["len"], len(DIRECT_UNFOLD_PROMPT))
        self.assertTrue(path.exists())
        self.assertEqual(path.parent.name, "color_pattern_direct")

    def test_openai_makes_one_edit_call_with_the_image_order_written_first(self):
        fake, path = self._run_openai([SimpleNamespace(b64_json=png_b64())])
        (call,) = fake.calls
        self.assertEqual(len(call["image"]), 4)
        header = (
            "첫 번째 이미지는 바깥쪽 측면(lateral), 두 번째 이미지는 안쪽 측면(medial), "
            "세 번째 이미지는 뒤쪽에서 본 모습(heel), "
            "마지막 이미지는 [가이드라인] 2D 펼침 틀 — 신발 사진이 아니야."
        )
        self.assertTrue(call["prompt"].startswith(header + "\n"))
        self.assertTrue(call["prompt"].endswith(DIRECT_UNFOLD_PROMPT))
        sent_last = Image.open(io.BytesIO(call["image"][-1][1]))
        self.assertEqual(sent_last.size, (4, 6))
        self.assertTrue(path.exists())

    def test_openai_header_lists_only_the_views_actually_sent(self):
        (self.shoe / "heel.png").unlink()
        fake, _ = self._run_openai([SimpleNamespace(b64_json=png_b64())])
        (call,) = fake.calls
        self.assertEqual(len(call["image"]), 3)
        self.assertTrue(call["prompt"].startswith(
            "첫 번째 이미지는 바깥쪽 측면(lateral), 두 번째 이미지는 안쪽 측면(medial), "
            "마지막 이미지는 [가이드라인] 2D 펼침 틀 — 신발 사진이 아니야.\n"
        ))

    def test_missing_image_raises_for_either_provider(self):
        with self.assertRaises(RuntimeError):
            self._run_google([engine.StepResponse(images=[])])
        with self.assertRaises(RuntimeError):
            self._run_openai([])

    def _saved_step(self):
        return (self.tmp / "outputs" / "run1" / "color_pattern_direct"
                / "step_1_direct_unfold.md").read_text(encoding="utf-8")

    def test_saved_step_records_the_prompt_actually_sent_and_the_response_text(self):
        self._run_openai([SimpleNamespace(b64_json=png_b64())])
        self.assertIn("첫 번째 이미지는 바깥쪽 측면(lateral)", self._saved_step())
        self._run_google([engine.StepResponse(text="모델 메모", images=[Image.new("RGB", (4, 6))])])
        self.assertIn("모델 메모", self._saved_step())

    def test_a_png_left_from_an_earlier_run_is_not_returned_as_this_result(self):
        self._run_google([engine.StepResponse(images=[Image.new("RGB", (4, 6))])])
        with self.assertRaises(RuntimeError):
            self._run_google([engine.StepResponse(images=[])])

    def test_shoe_without_side_or_heel_photos_fails_before_any_api_call(self):
        for name in ("lateral.png", "medial.png", "heel.png"):
            (self.shoe / name).unlink()
        out = engine.RunOutput(self.tmp / "outputs", "no_views")
        with patch.object(service.engine, "new_session",
                          side_effect=AssertionError("API 호출 전에 실패해야 한다")), \
             patch.object(openai_images, "_client",
                          side_effect=AssertionError("API 호출 전에 실패해야 한다")):
            for provider in ("google", "openai"):
                with self.assertRaises(FileNotFoundError):
                    service.run(self.shoe, self.guide, out, provider=provider)

    def test_generate_can_send_a_prompt_variant(self):
        """후속 실험 조건은 같은 입력에 프롬프트만 바꿔 보낸다."""
        client = RecordingClient([engine.StepResponse(images=[Image.new("RGB", (4, 6))])])
        with patch.object(service.engine, "new_session", lambda model: client):
            service.generate(photo_input.resolve(self.shoe), self.guide, "google", prompt="VARIANT")
        last = client.calls[0]["parts"][-1]
        self.assertEqual(last["len"], len("VARIANT"))

    def test_bad_guide_or_provider_fails_before_any_api_call(self):
        out = engine.RunOutput(self.tmp / "outputs", "bad")
        with patch.object(service.engine, "new_session",
                          side_effect=AssertionError("API 호출 전에 실패해야 한다")):
            with self.assertRaises(FileNotFoundError):
                service.run(self.shoe, self.tmp / "none.png", out)
            with self.assertRaises(ValueError):
                service.run(self.shoe, self.guide, out, provider="nope")


if __name__ == "__main__":
    unittest.main()
