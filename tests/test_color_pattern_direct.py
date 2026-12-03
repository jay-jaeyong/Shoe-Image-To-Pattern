"""color_pattern_direct 서비스 테스트. 세션과 OpenAI 클라이언트는 가짜다."""

import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image, ImageChops, ImageDraw

from services import engine, openai_images
from services.color_pattern import photo_input
from services.color_pattern.prompts import PATTERN_UNFOLD_PROMPT
from services.color_pattern_direct import service
from services.color_pattern_direct.background_cleanup import GuideOutlineError
from services.color_pattern_direct.prompts import DIRECT_UNFOLD_PROMPT
from scripts.experiments.direct_color_pattern.prompt_variants import (
    BASE_DIRECT_PROMPT, LABEL_COMPARE_PROMPT, V2_BASE_PROMPT,
)
from tests.golden_parts import RecordingClient, describe_part


# R5: 운영 프롬프트는 실험 5의 V2_BASE_PROMPT에 아래 세 문장만 더하거나 바꾼 것이다 (고정 문구).
OLD_EXCEPTION = "**단, 신발 원단에 원래 박혀 있는 로고와 글자는 실물의 일부니까 그대로 둬. 새로 붙이는 설명 라벨만 금지야**"
NEW_EXCEPTION = ("**단, 신발 원단에 원래 박혀 있는 로고와 글자는 실물의 일부니까 그대로 둬. 가이드라인에 적힌 라벨, "
                 "그리고 가이드라인에도 실물에도 없는 부위 이름·화살표·지시선 같은 설명 표시는 모두 결과물에 "
                 "남기면 안 돼**")
OUTLINE_ITEM = ("***가이드라인의 외곽선은 원단을 놓을 자리를 알려 주는 표시일 뿐이야. 결과물에 그 선을 테두리처럼 "
                "그리거나 원단 가장자리에 선으로 남기면 실패야. 원단의 가장자리는 원단 자체의 색으로 끝나야 해***")
LABEL_ITEM = ("***가이드라인의 라벨 글자('절개면', '바깥쪽 측면(lateral)', '안쪽 측면(medial)')와 회색 지시선은 "
              "결과물의 어디에도, 여백에도 남기면 안 돼. 가이드라인에 없는 라벨을 새로 지어 적어도 실패야***")


# 2026-12-03: 왼쪽 신발 한 짝 전제 (LABEL_COMPARE_PROMPT에서 바뀐 문장, 고정 문구).
LEFT_SHOE_ITEM = "***네 사진은 모두 왼쪽 신발 한 짝을 찍은 거야. 결과물은 그 왼쪽 신발 한 짝의 갑피를 펼친 컬러 패턴 한 덩어리야***"
BASELINE_PHOTO_ITEM = ("그중 '바깥쪽 측면(lateral)' 라벨이 붙은 사진이 기준 사진이야. "
                       "전체 형태와 비율은 이 사진을 따라")
HEEL_BACK_ITEM = ("뒤쪽(heel) 사진은 왼쪽 신발을 뒤에서 찍은 거야. 뒤에서 정면으로 찍었으면 바깥쪽(lateral) 절반은 "
                  "사진 왼쪽, 안쪽(medial) 절반은 사진 오른쪽이야. 바깥쪽 절반은 '바깥쪽 측면(lateral)'이라고 적힌 "
                  "반쪽의 절개면에, 안쪽 절반은 '안쪽 측면(medial)'이라고 적힌 반쪽의 절개면에 놓여")
MEDIAL_AS_PHOTOGRAPHED_ITEM = ("***안쪽면은 medial 사진에 찍힌 그대로 그려. lateral 사진을 반전해서 쓰지 마. "
                               "두 면은 실제로 다를 수 있어***")
HEEL_EDGE_ITEM = ("**medial 사진에서 가려진 뒤꿈치 쪽 안쪽면 가장자리는 '뒤쪽에서 본 모습(heel)' 사진에서 "
                  "근거를 찾아**")
HIDDEN_AREA_ITEM = ("2순위 — 사진에 안 찍혔어도 신발에 반드시 있는 자리(앞코 안쪽, 뒤꿈치 안쪽처럼 네 사진 어디에도 "
                    "안 보이는 자리)는 원단으로 채운다. 주변 원단과 네 사진에서 이어지는 근거로 복원한다")

VAMP_CONTINUITY_ITEM = ("***두 반쪽은 측면 사진 두 장을 오려서 좌우에 나란히 놓은 두 조각이 아니야. 두 반쪽은 발등(vamp)에서 "
                        "원단으로 이어진 한 장이야. 이어진 발등은 '위에서 본 모습(top)' 사진대로 그려***")
LACES_TONGUE_SUFFIX = (". 신발끈과 설포는 사진에 찍혀 있어도 옮기지 않는다. "
                       "끈이 꿰어 있던 아일릿은 빈 구멍으로 둔다")

# 2026-12-03: 가이드라인 크기 모순 해소 (4순위, 5순위, input[8], fit_rule[7], 고정 문구).
FIT_PRIORITY_4 = ("4순위 — 부품 경계, 재봉선, 아일릿 위치와 개수, 무늬 배치는 실물 비율 그대로 옮긴다. "
                  "가이드라인에 맞추려고 일부만 늘리거나 줄이거나 옮기지 않는다. "
                  "패턴 전체를 같은 비율로 줄이는 것은 여기에 해당하지 않는다")
FIT_PRIORITY_5 = ("5순위 — 패턴의 바깥 재단선은 가이드라인 외곽선과 같은 크기로 같은 자리에 놓는다. "
                  "패턴의 크기와 자리는 화면이 아니라 가이드라인 외곽선이 정한다. "
                  "4순위를 지키느라 패턴이 외곽선보다 커지면 패턴 전체를 같은 비율로 줄여 외곽선 안에 넣는다")
FIT_PHOTO_ITEM = ("그중 '바깥쪽 측면(lateral)' 라벨이 붙은 사진이 기준 사진이야. "
                  "부품의 형태와 부품끼리의 비율은 이 사진을 따라. 결과물의 바깥 형태와 크기는 가이드라인을 따라")
FIT_RULE_7 = ("***패턴이 가이드라인 밖으로 조금이라도 튀어나오거나 삐져나오면 안돼. "
              "넘치면 잘라내지 말고 패턴 전체를 줄여***")


class DirectPromptTest(unittest.TestCase):
    def test_prompt_never_mentions_the_survey(self):
        self.assertNotIn("명세서", DIRECT_UNFOLD_PROMPT)
        self.assertNotIn("Step 1", DIRECT_UNFOLD_PROMPT)

    def test_prompt_keeps_every_rule_key_in_order(self):
        expected = [key for key in json.loads(PATTERN_UNFOLD_PROMPT) if key != "pair_rule"]
        self.assertEqual(list(json.loads(DIRECT_UNFOLD_PROMPT)), expected)

    def test_prompt_is_the_v2_experiment_prompt_plus_the_label_and_outline_sentences(self):
        expected = json.loads(V2_BASE_PROMPT)
        background = expected["background_rule"]
        background[background.index(OLD_EXCEPTION)] = NEW_EXCEPTION
        expected["guideline_rule"] += [OUTLINE_ITEM, LABEL_ITEM]
        actual = json.loads(LABEL_COMPARE_PROMPT)
        self.assertEqual(list(actual), list(expected))
        self.assertEqual(actual, expected)

    def test_prompt_is_the_label_compare_prompt_plus_the_left_shoe_vamp_laces_and_fit_edits(self):
        expected = json.loads(LABEL_COMPARE_PROMPT)
        expected["input"].insert(0, LEFT_SHOE_ITEM)
        expected["input"][7] = BASELINE_PHOTO_ITEM
        del expected["pair_rule"]
        expected["heel_rule"][8] = HEEL_BACK_ITEM
        reconstruct = expected["reconstruct_rule"]
        reconstruct[6], reconstruct[7] = MEDIAL_AS_PHOTOGRAPHED_ITEM, HEEL_EDGE_ITEM
        for index in (13, 9, 8, 5):
            del reconstruct[index]
        del expected["task_rule"][5]
        expected["priority"][5] = HIDDEN_AREA_ITEM
        expected["input"].insert(3, VAMP_CONTINUITY_ITEM)
        expected["priority"][4] += LACES_TONGUE_SUFFIX
        expected["priority"][9], expected["priority"][10] = FIT_PRIORITY_4, FIT_PRIORITY_5
        expected["input"][8] = FIT_PHOTO_ITEM
        expected["fit_rule"][7] = FIT_RULE_7
        actual = json.loads(DIRECT_UNFOLD_PROMPT)
        self.assertEqual(list(actual), list(expected))
        self.assertEqual(actual, expected)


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


class ConfigRecordingClient(RecordingClient):
    """호출마다 넘겨받은 GenerateContentConfig 원본도 남긴다 (출력 토큰 한도를 보려고)."""

    def __init__(self, responses):
        super().__init__(responses)
        self.configs: list = []

    def send(self, parts, config=None):
        self.configs.append(config)
        return super().send(parts, config)


class SdkImage:
    """google.genai types.Image와 같은 모양: image_bytes와 save(location)만 있고 convert는 없다."""

    def __init__(self, picture: Image.Image):
        buf = io.BytesIO()
        picture.save(buf, format="PNG")
        self.image_bytes = buf.getvalue()
        self.mime_type = "image/png"

    def save(self, location) -> None:
        Path(location).write_bytes(self.image_bytes)


VIEW_TEXTS = ["[바깥쪽 측면(lateral)]", "[안쪽 측면(medial)]", "[뒤쪽에서 본 모습(heel)]", "[위에서 본 모습(top)]"]


class DirectServiceTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.shoe = self.tmp / "photos" / "shoe"
        self.shoe.mkdir(parents=True)
        for name in ("lateral.png", "medial.png", "heel.png", "top.png"):
            Image.new("RGB", (4, 4)).save(self.shoe / name)
        self.guide = self.tmp / "guideline_v2_2x3.png"
        Image.new("RGB", (4, 6)).save(self.guide)

    def _run(self, responses, label="run1", archive=None):
        """응답 목록을 세션마다 하나씩 준다 (빈 응답이면 새 세션으로 다시 요청하므로)."""
        sessions = []
        pending = list(responses)

        def fake_new_session(model):
            client = ConfigRecordingClient([pending.pop(0)])
            sessions.append((model, client))
            return client

        out = engine.RunOutput(self.tmp / "outputs", label)
        with patch.object(service.engine, "new_session", fake_new_session), \
             patch.object(openai_images, "_client", side_effect=AssertionError("운영 실행은 OpenAI를 부르지 않는다")):
            path = service.run(self.shoe, self.guide, out, archive)
        return sessions, path

    def test_one_gemini_call_with_four_labelled_photos_guide_and_prompt(self):
        Image.new("RGB", (4, 4)).save(self.shoe / "front.png")
        Image.new("RGB", (4, 4)).save(self.shoe / "bottom.png")
        sessions, path = self._run([engine.StepResponse(images=[Image.new("RGB", (4, 6))])])
        (model, client), = sessions
        self.assertEqual(model, "gemini-nano-banana-2.1")
        (call,) = client.calls
        texts = [p for p in call["parts"] if p["kind"] == "text"]
        self.assertEqual(texts, [describe_part(t) for t in
                                 VIEW_TEXTS + [photo_input.GUIDE_LABEL, DIRECT_UNFOLD_PROMPT]])
        self.assertEqual([p["kind"] for p in call["parts"]],
                         ["text", "pil"] * 4 + ["text", "pil", "text"])
        self.assertEqual(call["parts"][9]["size"], [4, 6])   # 틀
        self.assertTrue(path.exists())
        self.assertEqual(path.parent.name, "color_pattern_direct")

    def test_call_uses_the_dedicated_settings_with_an_output_token_limit(self):
        sessions, _ = self._run([engine.StepResponse(images=[Image.new("RGB", (4, 6))])])
        (_, client), = sessions
        self.assertEqual(client.calls[0]["config"]["image_config"], {"image_size": "2K", "aspect_ratio": "2:3"})
        self.assertEqual(client.calls[0]["config"]["temperature"], 0)
        self.assertEqual(client.calls[0]["config"]["thinking_level"].value, "HIGH")
        self.assertEqual(client.configs[0].max_output_tokens, 16384)

    def test_session_defaults_are_unchanged(self):
        from config.gemini import CHAT_CONFIG
        self.assertIsNone(CHAT_CONFIG.max_output_tokens)

    def test_an_empty_response_is_asked_again_in_a_new_session(self):
        archive = engine.HistoryArchive()
        sessions, path = self._run([engine.StepResponse(images=[]),
                                    engine.StepResponse(images=[Image.new("RGB", (4, 6))])], archive=archive)
        self.assertEqual(len(sessions), 2)
        self.assertEqual(len({id(c) for _, c in sessions}), 2)
        self.assertTrue(path.exists())
        self.assertEqual(len(archive.all()), 2)   # 두 세션의 턴을 모두 남긴다

    def test_three_empty_responses_fail_after_two_retries(self):
        empty = [engine.StepResponse(images=[])] * 3
        with self.assertRaises(service.NoImageError) as ctx:
            self._run(empty)
        self.assertTrue(str(ctx.exception).startswith(service.NoImageError.MESSAGE))

    def _empty(self, reason, text=""):
        return engine.StepResponse(images=[], text=text, finish_reason=reason,
                                   usage={"input_tokens": 9000, "output_tokens": 120, "thoughts_tokens": 800})

    def test_every_empty_attempt_is_logged_with_why_it_returned_no_image(self):
        long_text = "이미지를 만들 수 없습니다. " * 30
        responses = [self._empty("NO_IMAGE", long_text), self._empty("IMAGE_SAFETY"), self._empty(None)]
        with self.assertLogs(service.logger, "WARNING") as logs, self.assertRaises(service.NoImageError):
            self._run(responses)
        warnings = [r.getMessage() for r in logs.records if r.levelname == "WARNING"]
        self.assertEqual(len(warnings), 3)
        first = warnings[0]
        for part in ("1/3", "NO_IMAGE", "이미지 0장", "출력 120", "생각 800", "초"):
            self.assertIn(part, first)
        self.assertIn(long_text[:200], first)
        self.assertNotIn(long_text[:201], first)
        self.assertIn("IMAGE_SAFETY", warnings[1])
        self.assertIn("3/3", warnings[2])

    def test_no_image_error_lists_the_finish_reasons(self):
        responses = [self._empty("NO_IMAGE"), self._empty("NO_IMAGE"), self._empty("IMAGE_SAFETY")]
        with self.assertRaises(service.NoImageError) as ctx:
            self._run(responses)
        self.assertIn("NO_IMAGE, NO_IMAGE, IMAGE_SAFETY", str(ctx.exception))

    def test_attempt_records_are_saved_next_to_the_step(self):
        responses = [self._empty("NO_IMAGE", "메모"), engine.StepResponse(images=[Image.new("RGB", (4, 6))],
                                                                         finish_reason="STOP")]
        _, path = self._run(responses)
        records = json.loads((path.parent / "step_1_direct_unfold_attempts.json").read_text(encoding="utf-8"))
        self.assertEqual([(r["attempt"], r["finish_reason"], r["images"]) for r in records],
                         [(1, "NO_IMAGE", 0), (2, "STOP", 1)])
        self.assertEqual((records[0]["output_tokens"], records[0]["thoughts_tokens"], records[0]["text"]),
                         (120, 800, "메모"))
        self.assertIn("seconds", records[0])

    def test_attempt_records_are_saved_when_every_attempt_fails(self):
        with self.assertRaises(service.NoImageError):
            self._run([self._empty("NO_IMAGE")] * 3)
        folder = self.tmp / "outputs" / "run1" / "color_pattern_direct"
        records = json.loads((folder / "step_1_direct_unfold_attempts.json").read_text(encoding="utf-8"))
        self.assertEqual([r["finish_reason"] for r in records], ["NO_IMAGE"] * 3)

    def test_stale_raw_and_generated_pngs_are_cleared_before_a_run(self):
        self._run([engine.StepResponse(images=[Image.new("RGB", (4, 6))])])
        folder = self.tmp / "outputs" / "run1" / "color_pattern_direct"
        self.assertTrue((folder / "step_1_direct_unfold_raw_01.png").exists())
        with self.assertRaises(service.NoImageError):
            self._run([engine.StepResponse(images=[])] * 3)
        self.assertFalse((folder / "step_1_direct_unfold_raw_01.png").exists())
        self.assertFalse((folder / "step_1_direct_unfold_generated_01.png").exists())

    def test_a_guide_without_an_outline_fails_before_any_api_call(self):
        Image.new("RGB", (40, 60), (255, 255, 255)).save(self.guide)
        out = engine.RunOutput(self.tmp / "outputs", "no_outline")
        with patch.object(service.engine, "new_session",
                          side_effect=AssertionError("API 호출 전에 실패해야 한다")):
            with self.assertRaises(GuideOutlineError) as ctx:
                service.run(self.shoe, self.guide, out)
        self.assertIn("외곽선", str(ctx.exception))

    def test_a_missing_view_fails_before_any_api_call_and_names_the_view(self):
        for missing in ("lateral", "medial", "heel", "top"):
            with self.subTest(missing=missing):
                moved = self.tmp / f"{missing}.png"
                (self.shoe / f"{missing}.png").rename(moved)
                out = engine.RunOutput(self.tmp / "outputs", "no_views")
                with patch.object(service.engine, "new_session",
                                  side_effect=AssertionError("API 호출 전에 실패해야 한다")):
                    with self.assertRaises(FileNotFoundError) as ctx:
                        service.run(self.shoe, self.guide, out)
                self.assertIn(missing, str(ctx.exception))
                moved.rename(self.shoe / f"{missing}.png")

    def _outline_guide(self):
        """결과(400x600)의 패턴 자리(100, 150)~(300, 450)에 외곽선이 있는 틀."""
        frame = Image.new("RGB", (400, 600), (255, 255, 255))
        ImageDraw.Draw(frame).rectangle((100, 150, 300, 450), outline=(0, 0, 0), width=3)
        frame.save(self.guide)

    def test_raw_and_cleaned_images_are_both_saved_and_the_cleaned_one_is_returned(self):
        """배경에 떨어진 라벨 글자는 지운 결과를 돌려준다. 원본도 따로 남긴다 (R7, R9)."""
        self._outline_guide()
        generated = Image.new("RGB", (400, 600), (255, 255, 255))
        draw = ImageDraw.Draw(generated)
        draw.rectangle((100, 150, 300, 450), fill=(40, 80, 200))   # 패턴
        draw.rectangle((20, 20, 34, 40), fill=(0, 0, 0))            # 떨어진 라벨 글자
        _, path = self._run([engine.StepResponse(images=[generated])])
        folder = path.parent
        self.assertEqual(path.name, "step_1_direct_unfold_generated_01.png")
        raw = Image.open(folder / "step_1_direct_unfold_raw_01.png").convert("RGB")
        cleaned = Image.open(path).convert("RGB")
        self.assertIsNone(ImageChops.difference(raw, generated).getbbox())
        self.assertEqual(cleaned.size, generated.size)
        self.assertEqual(cleaned.crop((20, 20, 35, 41)).convert("L").getextrema(), (255, 255))
        self.assertIsNone(ImageChops.difference(cleaned.crop((90, 140, 311, 461)),
                                                generated.crop((90, 140, 311, 461))).getbbox())

    def test_an_sdk_image_response_is_decoded_before_cleanup(self):
        """실제 세션은 Pillow 이미지가 아니라 google.genai types.Image(image_bytes, save)를 돌려준다."""
        self._outline_guide()
        generated = Image.new("RGB", (400, 600), (255, 255, 255))
        ImageDraw.Draw(generated).rectangle((100, 150, 300, 450), fill=(40, 80, 200))
        ImageDraw.Draw(generated).rectangle((20, 20, 34, 40), fill=(0, 0, 0))
        _, path = self._run([engine.StepResponse(images=[SdkImage(generated)])])
        cleaned = Image.open(path).convert("RGB")
        self.assertEqual(cleaned.crop((20, 20, 35, 41)).convert("L").getextrema(), (255, 255))
        raw = Image.open(path.parent / "step_1_direct_unfold_raw_01.png").convert("RGB")
        self.assertIsNone(ImageChops.difference(raw, generated).getbbox())

    def test_only_the_cleaned_primary_image_is_saved_as_generated(self):
        _, path = self._run([engine.StepResponse(images=[Image.new("RGB", (4, 6)), Image.new("RGB", (4, 6), "red")])])
        names = sorted(p.name for p in path.parent.glob("*.png"))
        self.assertEqual(names, ["step_1_direct_unfold_generated_01.png", "step_1_direct_unfold_raw_01.png"])

    def test_the_log_says_the_erased_areas_take_the_background_colour(self):
        with self.assertLogs(service.logger, "INFO") as logs:
            self._run([engine.StepResponse(images=[Image.new("RGB", (4, 6))])])
        self.assertTrue(any("주변 배경색" in line for line in logs.output), logs.output)

    def test_a_stale_png_is_not_returned_when_this_run_did_not_write_one(self):
        """이전 실행의 결과 파일이 남아 있고 이번 저장이 실패하면 그 파일을 돌려주지 않는다."""
        self._run([engine.StepResponse(images=[Image.new("RGB", (4, 6))])])

        class NoImageOutput(engine.RunOutput):
            def save_step(self, **kwargs):
                return super().save_step(**{**kwargs, "generated_images": []})

        out = NoImageOutput(self.tmp / "outputs", "run1")
        with patch.object(service.engine, "new_session",
                          lambda model: RecordingClient([engine.StepResponse(images=[Image.new("RGB", (4, 6))])])):
            with self.assertRaises(RuntimeError):
                service.run(self.shoe, self.guide, out)

    def test_an_empty_photo_folder_names_all_four_views(self):
        empty = self.tmp / "photos" / "empty"
        empty.mkdir()
        out = engine.RunOutput(self.tmp / "outputs", "empty")
        with patch.object(service.engine, "new_session",
                          side_effect=AssertionError("API 호출 전에 실패해야 한다")):
            with self.assertRaises(photo_input.MissingViewsError) as ctx:
                service.run(empty, self.guide, out)
        self.assertIn("lateral, medial, heel, top", str(ctx.exception))

    def _saved_step(self, label="run1"):
        return (self.tmp / "outputs" / label / "color_pattern_direct"
                / "step_1_direct_unfold.md").read_text(encoding="utf-8")

    def test_saved_step_records_the_response_text(self):
        self._run([engine.StepResponse(text="모델 메모", images=[Image.new("RGB", (4, 6))])])
        self.assertIn("모델 메모", self._saved_step())

    def test_a_png_left_from_an_earlier_run_is_not_returned_as_this_result(self):
        self._run([engine.StepResponse(images=[Image.new("RGB", (4, 6))])])
        with self.assertRaises(RuntimeError):
            self._run([engine.StepResponse(images=[])] * 3)

    def test_bad_guide_fails_before_any_api_call(self):
        out = engine.RunOutput(self.tmp / "outputs", "bad")
        with patch.object(service.engine, "new_session",
                          side_effect=AssertionError("API 호출 전에 실패해야 한다")):
            with self.assertRaises(FileNotFoundError):
                service.run(self.shoe, self.tmp / "none.png", out)


class ExperimentGenerateTest(unittest.TestCase):
    """generate()는 실험 재현용이다. lateral·medial·heel 세 장과 공급자 선택을 그대로 둔다 (R2)."""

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

    def _openai(self, data):
        fake = FakeImages(data)
        with patch.object(openai_images, "_client", lambda: SimpleNamespace(images=fake)), \
             patch.object(service.engine, "new_session",
                          side_effect=AssertionError("OpenAI 경로는 Gemini 세션을 열지 않는다")):
            response = service.generate(photo_input.resolve(self.shoe), self.guide, "openai",
                                        prompt=BASE_DIRECT_PROMPT)
        return fake, response

    def test_openai_makes_one_edit_call_with_the_image_order_written_first(self):
        fake, response = self._openai([SimpleNamespace(b64_json=png_b64())])
        (call,) = fake.calls
        self.assertEqual(len(call["image"]), 4)
        header = (
            "첫 번째 이미지는 바깥쪽 측면(lateral), 두 번째 이미지는 안쪽 측면(medial), "
            "세 번째 이미지는 뒤쪽에서 본 모습(heel), "
            "마지막 이미지는 [가이드라인] 2D 펼침 틀 — 신발 사진이 아니야."
        )
        self.assertTrue(call["prompt"].startswith(header + "\n"))
        self.assertTrue(call["prompt"].endswith(BASE_DIRECT_PROMPT))
        sent_last = Image.open(io.BytesIO(call["image"][-1][1]))
        self.assertEqual(sent_last.size, (4, 6))
        self.assertEqual(len(response.images), 1)

    def test_openai_header_lists_only_the_views_actually_sent(self):
        (self.shoe / "heel.png").unlink()
        fake, _ = self._openai([SimpleNamespace(b64_json=png_b64())])
        (call,) = fake.calls
        self.assertEqual(len(call["image"]), 3)
        self.assertTrue(call["prompt"].startswith(
            "첫 번째 이미지는 바깥쪽 측면(lateral), 두 번째 이미지는 안쪽 측면(medial), "
            "마지막 이미지는 [가이드라인] 2D 펼침 틀 — 신발 사진이 아니야.\n"
        ))

    def test_google_sends_the_three_views_and_the_given_prompt_variant(self):
        """후속 실험 조건은 같은 입력에 프롬프트만 바꿔 보낸다."""
        client = RecordingClient([engine.StepResponse(images=[Image.new("RGB", (4, 6))])])
        with patch.object(service.engine, "new_session", lambda model: client):
            service.generate(photo_input.resolve(self.shoe), self.guide, "google", prompt="VARIANT")
        parts = client.calls[0]["parts"]
        self.assertEqual(len(parts), 9)
        self.assertEqual(parts[-1]["len"], len("VARIANT"))
        self.assertIsNone(client.calls[0]["config"])   # 실험 1·2와 같은 세션 기본 설정

    def test_shoe_without_side_or_heel_photos_fails_before_any_api_call(self):
        for name in ("lateral.png", "medial.png", "heel.png"):
            (self.shoe / name).unlink()
        with patch.object(service.engine, "new_session",
                          side_effect=AssertionError("API 호출 전에 실패해야 한다")), \
             patch.object(openai_images, "_client",
                          side_effect=AssertionError("API 호출 전에 실패해야 한다")):
            for provider in ("google", "openai"):
                with self.assertRaises(FileNotFoundError):
                    service.generate(photo_input.resolve(self.shoe), self.guide, provider, prompt="P")

    def test_unknown_provider_fails_before_any_api_call(self):
        with patch.object(service.engine, "new_session",
                          side_effect=AssertionError("API 호출 전에 실패해야 한다")):
            with self.assertRaises(ValueError):
                service.generate(photo_input.resolve(self.shoe), self.guide, "nope", prompt="P")


if __name__ == "__main__":
    unittest.main()
