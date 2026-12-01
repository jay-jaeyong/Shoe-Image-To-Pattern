"""OpenAI 키 읽기 테스트. 키 값은 로그와 예외 메시지에 남지 않아야 한다."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from config import api_config


class OpenAIKeyTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.key_file = Path(self._tmp.name) / "OpenAIkey"

    def _get(self, env: dict):
        with patch.object(api_config, "OPENAI_KEY_FILE", self.key_file), \
             patch.dict(os.environ, env, clear=True):
            return api_config.get_openai_api_key()

    def test_key_file_wins_over_the_environment(self):
        self.key_file.write_text("sk-file\n", encoding="utf-8")
        with self.assertLogs(api_config.logger, level="INFO") as logs:
            key = self._get({"OPENAI_API_KEY": "sk-env"})
        self.assertEqual(key, "sk-file")
        self.assertNotIn("sk-file", "\n".join(logs.output))

    def test_environment_is_the_fallback(self):
        self.assertEqual(self._get({"OPENAI_API_KEY": " sk-env "}), "sk-env")

    def test_key_with_inner_whitespace_is_rejected_naming_only_the_source(self):
        self.key_file.write_text("sk-one\nsk-two\n", encoding="utf-8")
        with self.assertRaises(EnvironmentError) as ctx:
            self._get({})
        self.assertIn("OpenAIkey", str(ctx.exception))
        self.assertNotIn("sk-", str(ctx.exception))

        self.key_file.unlink()
        with self.assertRaises(EnvironmentError) as ctx:
            self._get({"OPENAI_API_KEY": "sk-a sk-b"})
        self.assertIn("OPENAI_API_KEY", str(ctx.exception))
        self.assertNotIn("sk-", str(ctx.exception))

    def test_missing_key_raises_without_naming_a_value(self):
        with self.assertRaises(EnvironmentError) as ctx:
            self._get({})
        self.assertIn("config/OpenAIkey", str(ctx.exception))
        self.assertIn("OPENAI_API_KEY", str(ctx.exception))



class NonPrintableKeyTest(unittest.TestCase):
    """NUL 같은 보이지 않는 문자가 섞인 키는 출처만 밝히고 거부한다."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_gemini_key_with_a_nul_is_rejected(self):
        key_file = self.tmp / "APIkey"
        key_file.write_text("AIza-one\x00two", encoding="utf-8")
        with patch.object(api_config, "GEMINI_KEY_FILE", key_file), \
             patch.object(api_config, "EXTERNAL_KEY_FILES", ()), \
             patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(EnvironmentError) as ctx:
                api_config.get_api_key()
        self.assertIn("APIkey", str(ctx.exception))
        self.assertNotIn("AIza", str(ctx.exception))

    def test_openai_key_with_a_control_character_is_rejected(self):
        with patch.object(api_config, "OPENAI_KEY_FILE", self.tmp / "none"), \
             patch.dict(os.environ, {"OPENAI_API_KEY": "sk-one\x07two"}, clear=True):
            with self.assertRaises(EnvironmentError) as ctx:
                api_config.get_openai_api_key()
        self.assertIn("OPENAI_API_KEY", str(ctx.exception))
        self.assertNotIn("sk-", str(ctx.exception))

if __name__ == "__main__":
    unittest.main()
