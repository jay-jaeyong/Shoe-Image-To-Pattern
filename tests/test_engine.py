"""services/engine.py 세션·저장·히스토리 테스트."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

from services import engine


class NewSessionTest(unittest.TestCase):
    def test_new_session_passes_the_given_model(self):
        """모델은 서비스가 정한다. 엔진이 고정 상수를 쓰면 안 된다."""
        with patch.object(engine, "genai") as mock_genai, \
             patch.object(engine, "get_api_key", return_value="test-key"):
            engine.new_session("some-model")
        kwargs = mock_genai.Client.return_value.chats.create.call_args.kwargs
        self.assertEqual(kwargs["model"], "some-model")

    def test_session_keeps_its_client_alive(self):
        """genai.Client가 가비지 컬렉션되면 httpx 클라이언트가 닫혀 모든 send가
        'client has been closed'로 실패한다. 세션이 살아 있는 동안 클라이언트도 살아 있어야 한다."""
        import gc
        import weakref

        created = []

        class FakeClient:
            def __init__(self, api_key):
                self.chats = MagicMock()
                created.append(weakref.ref(self))

        with patch.object(engine.genai, "Client", FakeClient), \
             patch.object(engine, "get_api_key", return_value="test-key"):
            session = engine.new_session("m")
        gc.collect()
        (client_ref,) = created
        self.assertIsNotNone(client_ref(), "세션이 클라이언트를 붙잡고 있지 않다")
        self.assertIsNotNone(session)

    def test_send_retries_then_raises(self):
        with patch.object(engine, "genai") as mock_genai, \
             patch.object(engine, "get_api_key", return_value="test-key"), \
             patch.object(engine.time, "sleep"):
            chat = mock_genai.Client.return_value.chats.create.return_value
            chat.send_message.side_effect = RuntimeError("boom sk-secret")
            session = engine.new_session("m")
            with self.assertRaises(RuntimeError), \
                 self.assertLogs(engine.logger, level="WARNING") as logs:
                session.send(["hi"])
        self.assertEqual(chat.send_message.call_count, engine.MAX_RETRIES)
        # 재시도 경고에는 예외 종류만 남는다. 원문 메시지는 키를 담을 수 있다.
        self.assertIn("RuntimeError", "\n".join(logs.output))
        self.assertNotIn("sk-secret", "\n".join(logs.output))

    def test_send_reports_token_usage(self):
        """실험 기록(runs.jsonl)이 호출마다 토큰 사용량을 남긴다."""
        from google.genai import types
        response = types.GenerateContentResponse(
            candidates=[types.Candidate(content=types.Content(
                role="model", parts=[types.Part(text="ok")]))],
            usage_metadata=types.GenerateContentResponseUsageMetadata(
                prompt_token_count=11, candidates_token_count=22,
                thoughts_token_count=33, total_token_count=66,
            ),
        )
        with patch.object(engine, "genai") as mock_genai, \
             patch.object(engine, "get_api_key", return_value="test-key"):
            chat = mock_genai.Client.return_value.chats.create.return_value
            chat.send_message.return_value = response
            result = engine.new_session("m").send(["hi"])
        self.assertEqual(result.usage, {
            "prompt_tokens": 11, "output_tokens": 22,
            "thoughts_tokens": 33, "total_tokens": 66,
        })

    def test_send_reports_why_generation_stopped(self):
        """빈 이미지 응답의 원인을 실험 기록에 남긴다 (R58)."""
        from google.genai import types
        response = types.GenerateContentResponse(candidates=[types.Candidate(
            content=types.Content(role="model", parts=[types.Part(text="이미지를 만들 수 없어")]),
            finish_reason=types.FinishReason.IMAGE_SAFETY)])
        with patch.object(engine, "genai") as mock_genai, \
             patch.object(engine, "get_api_key", return_value="test-key"):
            chat = mock_genai.Client.return_value.chats.create.return_value
            chat.send_message.return_value = response
            result = engine.new_session("m").send(["hi"])
        self.assertEqual(result.finish_reason, "IMAGE_SAFETY")
        self.assertEqual(result.text, "이미지를 만들 수 없어")

    def test_blocked_response_is_an_empty_result_not_a_retry(self):
        """후보가 없는(차단된) 응답은 빈 결과다. 예외로 바꿔 재시도하면 유료 호출이 늘어난다."""
        from google.genai import types
        response = types.GenerateContentResponse(
            candidates=[],
            usage_metadata=types.GenerateContentResponseUsageMetadata(
                prompt_token_count=11, total_token_count=11,
            ),
        )
        with patch.object(engine, "genai") as mock_genai, \
             patch.object(engine, "get_api_key", return_value="test-key"):
            chat = mock_genai.Client.return_value.chats.create.return_value
            chat.send_message.return_value = response
            result = engine.new_session("m").send(["hi"])
        self.assertEqual(chat.send_message.call_count, 1)
        self.assertEqual((result.text, result.images), ("", []))
        self.assertEqual(result.usage["prompt_tokens"], 11)


class RunOutputTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_save_step_writes_under_the_service_folder(self):
        """스텝 번호는 서비스 폴더 안에서 1부터 다시 매긴다."""
        out = engine.RunOutput(self.tmp, "run1")
        path = out.save_step(
            service="sketch_pattern", step=1, name="line_art",
            description="스케치", prompt="p", response="r",
            generated_images=[Image.new("RGB", (2, 2))],
        )
        self.assertEqual(path.parent.name, "sketch_pattern")
        self.assertEqual(path.name, "step_1_line_art.md")
        self.assertTrue(
            (self.tmp / "run1" / "sketch_pattern" / "step_1_line_art_generated_01.png").exists()
        )

    def test_step_markdown_heading_is_provider_neutral(self):
        """OpenAI 응답도 같은 형식으로 저장한다."""
        out = engine.RunOutput(self.tmp, "run3")
        path = out.save_step(service="color_pattern_direct", step=1, name="direct_unfold",
                             description="d", prompt="p", response="r")
        text = path.read_text(encoding="utf-8")
        self.assertIn("## 모델 응답", text)
        self.assertNotIn("Gemini 응답", text)

    def test_chat_history_tolerates_a_turn_without_parts_or_role(self):
        """실제 Gemini 히스토리에는 parts가 None인 턴이 있다. 이미지를 저장한 뒤 여기서 멈추면 안 된다."""
        import json
        from types import SimpleNamespace
        out = engine.RunOutput(self.tmp, "run4")
        out.save_final(text="", generated_images=[], chat_history=[
            SimpleNamespace(role="user", parts=[SimpleNamespace(text="안녕", inline_data=None)]),
            SimpleNamespace(role="model", parts=None),
            SimpleNamespace(parts=[]),
        ])
        saved = json.loads((self.tmp / "run4" / "chat_history.json").read_text(encoding="utf-8"))
        self.assertEqual(saved, [
            {"role": "user", "parts": [{"type": "text", "content": "안녕"}]},
            {"role": "model", "parts": []},
            {"role": None, "parts": []},
        ])

    def test_run_dir_is_not_created_until_a_save(self):
        engine.RunOutput(self.tmp, "run2")
        self.assertFalse((self.tmp / "run2").exists())


class HistoryArchiveTest(unittest.TestCase):
    def test_archive_keeps_turns_from_every_session(self):
        """서비스마다 세션이 다르므로, 합쳐두지 않으면 앞 서비스의 턴이
        chat_history.json에서 사라진다."""
        archive = engine.HistoryArchive()
        archive.extend(["a", "b"])
        archive.extend(["c"])
        self.assertEqual(archive.all(), ["a", "b", "c"])


if __name__ == "__main__":
    unittest.main()
