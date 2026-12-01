"""바로 생성 실험 실행기 테스트. 서비스 호출은 가짜다."""

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts.experiments.direct_color_pattern import run_experiment as runner
from services.engine import StepResponse


def survey_json(n: int) -> str:
    return json.dumps({"분석대상짝": "왼발", "부품목록": [], "표식목록": [], "미확인목록": [str(n)]},
                      ensure_ascii=False)


class FakeServices:
    def __init__(self, empty_first=(), always_empty=(), raise_on=()):
        self.surveys = 0
        self.generates = []
        self._empty_first = set(empty_first)    # (조건, 신발) 첫 호출만 빈 응답
        self._always_empty = set(always_empty)  # (조건, 신발) 늘 빈 응답
        self._raise_on = set(raise_on)          # (조건, 신발) 첫 호출에서 예외

    def survey(self, photos):
        self.surveys += 1
        return survey_json(self.surveys), {"total_tokens": 7}

    def generate(self, condition, photos, guide_path, survey_text):
        self.generates.append((condition, survey_text))
        key = (condition, Path(photos[0][1]).parent.name)
        if key in self._empty_first:
            self._empty_first.discard(key)
            return StepResponse(images=[], usage={"total_tokens": 1})
        if key in self._raise_on:
            self._raise_on.discard(key)
            raise RuntimeError("secret message with sk-key")
        if key in self._always_empty:
            return StepResponse(images=[], usage={"total_tokens": 1})
        return StepResponse(images=[Image.new("RGB", (4, 6))], usage={"total_tokens": 5})


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.photos = self.tmp / "photos"
        for shoe in runner.SHOES:
            (self.photos / shoe).mkdir(parents=True)
            for i, view in enumerate(("lateral", "medial", "heel", "top")):
                Image.new("RGB", (4, 4), (i * 40, 0, 0)).save(self.photos / shoe / f"{view}.png")
        self.guide = self.tmp / "guideline_2x3.png"
        Image.new("RGB", (4, 6)).save(self.guide)
        self.out = self.tmp / "out"

    def _run(self, services, **kwargs):
        return runner.run_experiment(self.photos, self.guide, self.out, services, **kwargs)

    def _rows(self):
        lines = (self.out / "runs.jsonl").read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]

    def test_three_conditions_five_shoes_four_runs_make_sixty_images_and_rows(self):
        paths = self._run(FakeServices())
        self.assertEqual(len(paths), 60)
        self.assertTrue(all(p.exists() for p in paths))
        self.assertIn(self.out / "direct_openai" / "asics_GEL_SONOMA" / "run_4.png", paths)
        rows = self._rows()
        self.assertEqual(len(rows), 60)
        row = next(r for r in rows if r["condition"] == "upgraded")
        for key in ("condition", "shoe", "run", "model", "settings", "input_hashes",
                    "usage", "seconds", "empty_retries"):
            self.assertIn(key, row)
        self.assertEqual(set(row["input_hashes"]),
                         {"lateral", "medial", "heel", "guide", "prompt", "survey"})
        direct = next(r for r in rows if r["condition"] == "direct_openai")
        self.assertNotIn("survey", direct["input_hashes"])
        self.assertEqual(direct["model"], "gpt-image-2.6-sunburst")

    def test_upgraded_condition_makes_one_survey_per_shoe_and_reuses_it(self):
        services = FakeServices()
        self._run(services)
        self.assertEqual(services.surveys, 5)
        rows = [r for r in self._rows() if r["condition"] == "upgraded"
                and r["shoe"] == "adidas_liteblaze"]
        self.assertEqual(len({r["input_hashes"]["survey"] for r in rows}), 1)
        self.assertTrue(all(s is None for c, s in services.generates if c != "upgraded"))

    def test_an_empty_response_is_requested_once_more_and_counted(self):
        self._run(FakeServices(empty_first={("direct_google", "nike_shox_ride_2")}))
        rows = self._rows()
        self.assertEqual(len(rows), 60)
        retried = [r for r in rows if r["empty_retries"]]
        self.assertEqual([(r["condition"], r["shoe"], r["run"], r["empty_retries"]) for r in retried],
                         [("direct_google", "nike_shox_ride_2", 1, 1)])
        self.assertEqual(retried[0]["usage"], {"total_tokens": 6}, "두 번의 요청을 합친 사용량")
        self.assertTrue((self.out / "direct_google" / "nike_shox_ride_2" / "run_1.png").exists())

    def test_existing_runs_are_skipped_so_a_stopped_run_can_resume(self):
        self._run(FakeServices())
        (self.out / "upgraded" / "adidas_liteblaze" / "run_3.png").unlink()
        services = FakeServices()
        self._run(services)
        self.assertEqual([c for c, _ in services.generates], ["upgraded"])
        self.assertEqual(services.surveys, 0, "저장된 명세서를 다시 쓴다")
        rows = self._rows()
        self.assertEqual(len(rows), 61)
        same_shoe = [r for r in rows if r["condition"] == "upgraded"
                     and r["shoe"] == "adidas_liteblaze"]
        self.assertEqual(len({r["input_hashes"]["survey"] for r in same_shoe}), 1)


    def test_a_run_still_empty_after_the_retry_is_final_on_resume_unless_asked(self):
        key = ("direct_openai", "asics_GEL_SONOMA")
        self._run(FakeServices(always_empty={key}))
        rows = [r for r in self._rows() if (r["condition"], r["shoe"]) == key]
        self.assertEqual([r["status"] for r in rows], ["no_image"] * 4)
        self.assertTrue(all(r["image"] is None and r["empty_retries"] == 1 for r in rows))

        services = FakeServices()
        self._run(services)
        self.assertEqual(services.generates, [])

        services = FakeServices()
        paths = self._run(services, rerun_empty=True)
        self.assertEqual(len(services.generates), 4)
        self.assertEqual(len(paths), 60)

    def test_survey_usage_is_recorded_exactly_once_even_after_a_crash(self):
        shoe = "adidas_liteblaze"
        with self.assertRaises(RuntimeError):
            self._run(FakeServices(raise_on={("upgraded", shoe)}))
        self._run(FakeServices())
        rows = [r for r in self._rows() if r["condition"] == "upgraded" and r["shoe"] == shoe
                and r["status"] != "error"]
        self.assertEqual(len(rows), 4)
        self.assertEqual(sum(1 for r in rows if "survey_usage" in r), 1)
        self.assertEqual(len({r["input_hashes"]["survey"] for r in rows}), 1)

    def test_a_cached_survey_that_does_not_validate_is_not_reused(self):
        self._run(FakeServices())
        shoe_dir = self.out / "upgraded" / "adidas_liteblaze"
        (shoe_dir / "run_1.png").unlink()
        cache = shoe_dir / "survey.json"
        cache.write_text(json.dumps({"survey": "not json", "usage": None}), encoding="utf-8")
        services = FakeServices()
        with self.assertRaises(ValueError):
            self._run(services)
        self.assertEqual(services.generates, [])

    def test_a_bad_guide_fails_before_any_paid_call(self):
        services = FakeServices()
        with self.assertRaises(FileNotFoundError):
            runner.run_experiment(self.photos, self.tmp / "none.png", self.out, services)
        self.assertEqual((services.surveys, services.generates), (0, []))

    def test_a_failing_call_is_logged_without_its_message_then_raised(self):
        key = ("direct_google", "asics_gel_kayano_14")
        with self.assertRaises(RuntimeError):
            self._run(FakeServices(raise_on={key}), conditions=("direct_google",))
        (row,) = self._rows()
        self.assertEqual((row["condition"], row["shoe"], row["run"]), (*key, 1))
        self.assertEqual((row["status"], row["error"]), ("error", "RuntimeError"))
        self.assertIn("seconds", row)
        self.assertNotIn("secret", json.dumps(row))


    def test_an_error_after_an_empty_attempt_keeps_what_was_already_known(self):
        key = ("direct_openai", "asics_gel_kayano_14")
        with self.assertRaises(RuntimeError):
            self._run(FakeServices(empty_first={key}, raise_on={key}), conditions=("direct_openai",))
        (row,) = self._rows()
        self.assertEqual(row["status"], "error")
        self.assertEqual(row["empty_retries"], 1)
        self.assertEqual(row["usage"], {"total_tokens": 1})
        self.assertEqual(row["model"], "gpt-image-2.6-sunburst")
        self.assertIn("size", row["settings"])
        self.assertIn("prompt", row["input_hashes"])

    def test_repeated_conditions_run_once(self):
        services = FakeServices()
        paths = self._run(services, conditions=("direct_google", "direct_google"))
        self.assertEqual(len(paths), 20)
        self.assertEqual(len(services.generates), 20)


class MainTest(unittest.TestCase):
    def test_a_failure_prints_only_type_status_and_request_id(self):
        import contextlib
        import io
        from unittest.mock import patch

        def boom(*args, **kwargs):
            exc = RuntimeError("Incorrect API key provided: sk-secret")
            exc.status_code, exc.request_id = 401, "req_9"
            raise exc

        buf = io.StringIO()
        with patch.object(runner, "run_experiment", boom), \
             patch.object(runner, "setup_logging", lambda *a, **k: None), \
             contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = runner.main([])
        self.assertNotEqual(code, 0)
        for part in ("RuntimeError", "401", "req_9"):
            self.assertIn(part, buf.getvalue())
        self.assertNotIn("sk-secret", buf.getvalue())

if __name__ == "__main__":
    unittest.main()
