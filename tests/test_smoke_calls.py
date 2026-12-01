"""시험 호출 스크립트의 실패 보고 테스트. API는 호출하지 않는다."""

import unittest
from types import SimpleNamespace

from scripts.experiments.direct_color_pattern import smoke_calls


class DescribeErrorTest(unittest.TestCase):
    def test_reports_type_status_and_request_id_but_never_the_message(self):
        exc = RuntimeError("Incorrect API key provided: sk-secret")
        exc.status_code = 401
        exc.request_id = "req_123"
        text = smoke_calls.describe_error(exc)
        self.assertIn("RuntimeError", text)
        self.assertIn("401", text)
        self.assertIn("req_123", text)
        self.assertNotIn("sk-secret", text)

    def test_request_id_can_come_from_response_headers(self):
        exc = ValueError("boom sk-secret")
        exc.code = 400
        exc.response = SimpleNamespace(headers={"x-request-id": "abc"})
        text = smoke_calls.describe_error(exc)
        self.assertIn("400", text)
        self.assertIn("abc", text)
        self.assertNotIn("sk-secret", text)


class DescribeWrappedErrorTest(unittest.TestCase):
    def test_the_cause_of_a_wrapped_error_is_described_too(self):
        """엔진은 재시도 끝에 RuntimeError로 감싸 던진다. 원래 HTTP 상태가 사라지면 안 된다."""
        cause = ValueError("sk-secret")
        cause.code = 429
        try:
            raise RuntimeError("Gemini API 호출이 3회 실패했습니다.") from cause
        except RuntimeError as exc:
            text = smoke_calls.describe_error(exc)
        self.assertIn("RuntimeError", text)
        self.assertIn("ValueError", text)
        self.assertIn("429", text)
        self.assertNotIn("sk-secret", text)


class CheckSizesTest(unittest.TestCase):
    def test_no_image_or_an_unexpected_size_is_a_failure(self):
        with self.assertRaises(smoke_calls.SmokeCheckFailed):
            smoke_calls.check_sizes([], (848, 1264))
        with self.assertRaises(smoke_calls.SmokeCheckFailed):
            smoke_calls.check_sizes([(1024, 1536)], (1696, 2544))
        smoke_calls.check_sizes([(848, 1264)], (848, 1264))


if __name__ == "__main__":
    unittest.main()
