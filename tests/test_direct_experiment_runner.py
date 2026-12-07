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


def without_seconds(attempts):
    """시도별 소요 시간은 매번 달라서 따로 본다."""
    return [{k: v for k, v in a.items() if k != "seconds"} for a in attempts]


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


class HeelToeRunnerTest(unittest.TestCase):
    """2026-12-01 후속 실험: direct_google과 같은 설정에 프롬프트만 다른 두 조건."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.photos = self.tmp / "photos"
        for shoe in runner.SHOES:
            (self.photos / shoe).mkdir(parents=True)
            for view in ("lateral", "medial", "heel"):
                Image.new("RGB", (4, 4)).save(self.photos / shoe / f"{view}.png")
        self.guide = self.tmp / "guideline_2x3.png"
        Image.new("RGB", (4, 6)).save(self.guide)
        self.out = self.tmp / "2026-12-01_heel_toe"

    def test_two_new_conditions_make_forty_images_under_their_own_root(self):
        services = FakeServices()
        paths = runner.run_experiment(self.photos, self.guide, self.out, services,
                                      conditions=runner.HEEL_TOE_CONDITIONS)
        self.assertEqual(runner.HEEL_TOE_CONDITIONS, ("heel_strict", "toe_stop"))
        self.assertEqual(len(paths), 40)
        self.assertTrue((self.out / "toe_stop" / "nike_shox_ride_2" / "run_4.png").exists())
        rows = [json.loads(l) for l in (self.out / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 40)
        by_condition = {r["condition"]: r for r in rows}
        for condition in ("heel_strict", "toe_stop"):
            row = by_condition[condition]
            self.assertEqual(row["model"], "gemini-nano-banana-2.1")
            self.assertEqual(row["settings"], runner.GEMINI_SETTINGS)
            self.assertNotIn("survey", row["input_hashes"])
        self.assertNotEqual(by_condition["heel_strict"]["input_hashes"]["prompt"],
                            by_condition["toe_stop"]["input_hashes"]["prompt"])

    def test_each_condition_hashes_the_prompt_it_sends(self):
        from scripts.experiments.direct_color_pattern import prompt_variants
        import hashlib
        expected = {"heel_strict": prompt_variants.HEEL_STRICT_PROMPT,
                    "toe_stop": prompt_variants.TOE_STOP_PROMPT,
                    "direct_google": prompt_variants.BASE_DIRECT_PROMPT}
        self.assertEqual(runner.GOOGLE_DIRECT_PROMPTS, expected)
        runner.run_experiment(self.photos, self.guide, self.out, FakeServices(),
                              conditions=("heel_strict", "toe_stop"), shoes=runner.SHOES[:1], runs=1)
        rows = [json.loads(l) for l in (self.out / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
        for row in rows:
            self.assertEqual(row["input_hashes"]["prompt"],
                             hashlib.sha256(expected[row["condition"]].encode("utf-8")).hexdigest())

    def test_control_images_are_copied_never_moved_or_overwritten(self):
        source = self.tmp / "2026-11-30_direct" / "direct_google"
        for shoe in runner.SHOES:
            for n in range(1, 5):
                (source / shoe).mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (4, 6), (n, 0, 0)).save(source / shoe / f"run_{n}.png")
        copied = runner.copy_control(source, self.out)
        self.assertEqual(len(copied), 20)
        self.assertTrue((source / "adidas_liteblaze" / "run_3.png").exists())
        target = self.out / "control" / "adidas_liteblaze" / "run_3.png"
        self.assertEqual(target.read_bytes(), (source / "adidas_liteblaze" / "run_3.png").read_bytes())

        Image.new("RGB", (9, 9)).save(target)          # 이미 있는 파일은 덮어쓰지 않는다
        self.assertEqual(runner.copy_control(source, self.out), [])
        self.assertEqual(Image.open(target).size, (9, 9))


class TemplateTopRunnerTest(unittest.TestCase):
    """실험 3: 틀(current·open) × top 사진(notop·top), 자른 heel 반쪽, 신발 8종 × 2회."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.photos, self.crops = self.tmp / "photos", self.tmp / "crops"
        for shoe in runner.TEMPLATE_SHOES:
            (self.photos / shoe).mkdir(parents=True)
            (self.crops / shoe).mkdir(parents=True)
            for view in ("lateral", "medial", "heel", "top"):
                Image.new("RGB", (4, 4)).save(self.photos / shoe / f"{view}.png")
            for name in ("heel_lateral", "heel_medial", "top"):
                Image.new("RGB", (5, 5), (len(name), 0, 0)).save(self.crops / shoe / f"{name}.png")
        self.guide, self.open_guide = self.tmp / "current.png", self.tmp / "open.png"
        Image.new("RGB", (4, 6)).save(self.guide)
        Image.new("RGB", (4, 6), "white").save(self.open_guide)
        self.out = self.tmp / "template_top"

    def _run(self, services, **kwargs):
        return runner.run_experiment(
            self.photos, self.guide, self.out, services, conditions=runner.TEMPLATE_TOP_CONDITIONS,
            shoes=runner.TEMPLATE_SHOES, runs=runner.TEMPLATE_RUNS,
            crops_root=self.crops, open_guide_path=self.open_guide, **kwargs)

    def _rows(self):
        return [json.loads(l) for l in (self.out / "runs.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_four_conditions_eight_shoes_two_runs_make_sixty_four_images(self):
        self.assertEqual(runner.TEMPLATE_TOP_CONDITIONS,
                         ("current_notop", "current_top", "open_notop", "open_top"))
        self.assertEqual(len(runner.TEMPLATE_SHOES), 8)
        self.assertEqual(runner.EXPERIMENTS["template_top"][0], Path("outputs/experiments/template_top"))
        paths = self._run(FakeServices())
        self.assertEqual(len(paths), 64)
        self.assertTrue((self.out / "open_top" / "nike_zoom_vomero_5" / "run_2.png").exists())
        self.assertEqual(len(self._rows()), 64)

    def test_each_condition_gets_its_frame_photos_and_prompt(self):
        from scripts.experiments.direct_color_pattern import prompt_variants
        import hashlib
        sha = lambda b: hashlib.sha256(b).hexdigest()
        services = FakeServices()
        seen = {}
        original = services.generate

        def spy(condition, photos, guide_path, survey_text):
            seen.setdefault(condition, ([label for label, _ in photos], guide_path))
            return original(condition, photos, guide_path, survey_text)

        services.generate = spy
        self._run(services, )
        heel_labels = ["바깥쪽 측면(lateral)", "안쪽 측면(medial)",
                       "뒤쪽에서 본 모습(heel)의 바깥쪽(lateral) 절반", "뒤쪽에서 본 모습(heel)의 안쪽(medial) 절반"]
        self.assertEqual(seen["current_notop"], (heel_labels, self.guide))
        self.assertEqual(seen["open_top"], (heel_labels + ["위에서 본 모습(top)"], self.open_guide))
        rows = {r["condition"]: r for r in self._rows()}
        for condition, prompt in (("current_notop", prompt_variants.HEEL_HALVES_PROMPT),
                                  ("open_top", prompt_variants.HEEL_HALVES_TOP_PROMPT)):
            row = rows[condition]
            self.assertEqual(row["model"], "gemini-nano-banana-2.1")
            self.assertEqual(row["settings"], runner.GEMINI_SETTINGS)
            self.assertEqual(row["input_hashes"]["prompt"], sha(prompt.encode("utf-8")))
        self.assertEqual(set(rows["current_notop"]["input_hashes"]),
                         {"lateral", "medial", "heel_lateral", "heel_medial", "guide", "prompt"})
        self.assertIn("top", rows["open_top"]["input_hashes"])
        self.assertEqual(rows["open_top"]["input_hashes"]["guide"], sha(self.open_guide.read_bytes()))
        self.assertEqual(rows["current_notop"]["input_hashes"]["guide"], sha(self.guide.read_bytes()))

    def test_a_missing_crop_or_open_frame_fails_before_any_paid_call(self):
        (self.crops / runner.TEMPLATE_SHOES[-1] / "top.png").unlink()
        services = FakeServices()
        with self.assertRaises(FileNotFoundError):
            self._run(services)
        self.assertEqual(services.generates, [])
        self.open_guide.unlink()
        with self.assertRaises(FileNotFoundError):
            runner.run_experiment(self.photos, self.guide, self.out, services,
                                  conditions=("open_notop",), shoes=runner.TEMPLATE_SHOES[:1],
                                  crops_root=self.crops, open_guide_path=self.open_guide)
        self.assertEqual(services.generates, [])


class V2TemplateRunnerTest(unittest.TestCase):
    """실험 4: 반전 틀(mirror_top)과 v2 틀(v2_top), 신발 8종 × 2회, 빈 응답 최대 2회 재요청."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.photos = self.tmp / "photos"
        for shoe in runner.TEMPLATE_SHOES:
            (self.photos / shoe).mkdir(parents=True)
            for view in ("lateral", "medial", "heel", "top", "front"):
                Image.new("RGB", (4, 4)).save(self.photos / shoe / f"{view}.png")
        self.guides = {"mirror_top": self.tmp / "mirror.png", "v2_top": self.tmp / "v2.png"}
        Image.new("RGB", (4, 6), "red").save(self.guides["mirror_top"])
        Image.new("RGB", (4, 6), "blue").save(self.guides["v2_top"])
        self.guide = self.tmp / "default.png"
        Image.new("RGB", (4, 6)).save(self.guide)
        self.out = self.tmp / "v2_template"

    def _run(self, services, **kwargs):
        kwargs.setdefault("conditions", runner.V2_CONDITIONS)
        kwargs.setdefault("shoes", runner.TEMPLATE_SHOES)
        return runner.run_experiment(self.photos, self.guide, self.out, services,
                                     runs=2, condition_guides=self.guides, **kwargs)

    def _rows(self):
        return [json.loads(l) for l in (self.out / "runs.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_two_conditions_eight_shoes_two_runs_make_thirty_two_images(self):
        self.assertEqual(runner.V2_CONDITIONS, ("mirror_top", "v2_top"))
        self.assertEqual(runner.EXPERIMENTS["v2_template"][:2],
                         (Path("outputs/experiments/v2_template"), runner.V2_CONDITIONS))
        self.assertEqual(runner.V2_GUIDES, {"mirror_top": Path("inputs/guides/guideline_2x3_mirror.png"),
                                            "v2_top": Path("inputs/guides/guideline_v2_2x3.png")})
        self.assertEqual(len(self._run(FakeServices())), 32)

    def test_each_condition_sends_side_heel_top_photos_with_its_frame_and_prompt(self):
        from scripts.experiments.direct_color_pattern import prompt_variants
        import hashlib
        services, seen = FakeServices(), {}
        original = services.generate

        def spy(condition, photos, guide_path, survey_text):
            seen.setdefault(condition, ([Path(p).name for _, p in photos], guide_path))
            return original(condition, photos, guide_path, survey_text)

        services.generate = spy
        self._run(services, shoes=runner.TEMPLATE_SHOES[:1])
        for condition in runner.V2_CONDITIONS:
            self.assertEqual(seen[condition],
                             (["lateral.png", "medial.png", "heel.png", "top.png"], self.guides[condition]))
        rows = {r["condition"]: r for r in self._rows()}
        expected = {"mirror_top": prompt_variants.MIRROR_TOP_PROMPT, "v2_top": prompt_variants.V2_TOP_PROMPT}
        for condition, prompt in expected.items():
            hashes = rows[condition]["input_hashes"]
            self.assertEqual(set(hashes), {"lateral", "medial", "heel", "top", "guide", "prompt"})
            self.assertEqual(hashes["prompt"], hashlib.sha256(prompt.encode("utf-8")).hexdigest())
            self.assertEqual(rows[condition]["model"], "gemini-nano-banana-2.1")

    def test_empty_replies_are_retried_twice_and_every_attempt_is_recorded(self):
        key = ("v2_top", runner.TEMPLATE_SHOES[0])

        class Recording(FakeServices):
            def generate(self, condition, photos, guide_path, survey_text):
                response = super().generate(condition, photos, guide_path, survey_text)
                response.finish_reason = "STOP" if response.images else "IMAGE_SAFETY"
                response.text = "" if response.images else "만들 수 없어"
                return response

        services = Recording(always_empty={key})
        self._run(services, shoes=runner.TEMPLATE_SHOES[:1])
        rows = [r for r in self._rows() if (r["condition"], r["shoe"]) == key]
        self.assertEqual(len(services.generates), 2 + 2 * 3)   # mirror 2회 + v2 2회 × 3번씩
        for row in rows:
            self.assertEqual((row["status"], row["empty_retries"]), ("no_image", 2))
            self.assertEqual(without_seconds(row["attempts"]),
                             [{"finish_reason": "IMAGE_SAFETY", "text": "만들 수 없어", "images": 0,
                               "usage": {"total_tokens": 1}}] * 3)
            self.assertEqual(row["usage"], {"total_tokens": 3})
        ok = next(r for r in self._rows() if r["condition"] == "mirror_top")
        self.assertEqual(without_seconds(ok["attempts"]),
                         [{"finish_reason": "STOP", "text": "", "images": 1, "usage": {"total_tokens": 5}}])
        for row in self._rows():
            for attempt in row["attempts"]:
                self.assertIsInstance(attempt["seconds"], float)
                self.assertGreaterEqual(attempt["seconds"], 0)

    def test_a_missing_frame_or_photo_fails_before_any_paid_call(self):
        services = FakeServices()
        (self.photos / runner.TEMPLATE_SHOES[-1] / "heel.png").unlink()
        with self.assertRaises(FileNotFoundError):
            self._run(services)
        self.assertEqual(services.generates, [])


class ToeLabelRunnerTest(unittest.TestCase):
    """실험 5: v2 틀(v2_base)과 토캡 절개 라벨 틀(v2_toelabel), 신발 8종 × 2회 (R62, R66)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.photos = self.tmp / "photos"
        for shoe in runner.TEMPLATE_SHOES:
            (self.photos / shoe).mkdir(parents=True)
            for view in ("lateral", "medial", "heel", "top", "front"):
                Image.new("RGB", (4, 4)).save(self.photos / shoe / f"{view}.png")
        self.guides = {"v2_base": self.tmp / "v2.png", "v2_toelabel": self.tmp / "toe.png"}
        Image.new("RGB", (4, 6), "blue").save(self.guides["v2_base"])
        Image.new("RGB", (4, 6), "green").save(self.guides["v2_toelabel"])
        self.guide = self.tmp / "default.png"
        Image.new("RGB", (4, 6)).save(self.guide)
        self.out = self.tmp / "toe_label"

    def _run(self, services, **kwargs):
        kwargs.setdefault("shoes", runner.TEMPLATE_SHOES)
        return runner.run_experiment(self.photos, self.guide, self.out, services, conditions=runner.TOE_LABEL_CONDITIONS,
                                     runs=2, condition_guides=self.guides, **kwargs)

    def _rows(self):
        return [json.loads(l) for l in (self.out / "runs.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_two_conditions_eight_shoes_two_runs_make_thirty_two_images(self):
        self.assertEqual(runner.TOE_LABEL_CONDITIONS, ("v2_base", "v2_toelabel"))
        self.assertEqual(runner.EXPERIMENTS["toe_label"],
                         (Path("outputs/experiments/toe_label"), runner.TOE_LABEL_CONDITIONS, runner.TEMPLATE_SHOES, 2))
        self.assertEqual(len(runner.TEMPLATE_SHOES), 8)
        self.assertEqual(runner.TOE_LABEL_GUIDES, {"v2_base": Path("inputs/guides/guideline_v2_2x3.png"),
                                                   "v2_toelabel": Path("inputs/guides/guideline_v2_2x3_toe.png")})
        self.assertEqual(len(self._run(FakeServices())), 32)

    def test_each_condition_sends_side_heel_top_photos_with_its_frame_prompt_and_token_limit(self):
        from scripts.experiments.direct_color_pattern import prompt_variants
        import hashlib
        services, seen = FakeServices(), {}
        original = services.generate

        def spy(condition, photos, guide_path, survey_text):
            seen.setdefault(condition, ([Path(p).name for _, p in photos], guide_path))
            return original(condition, photos, guide_path, survey_text)

        services.generate = spy
        self._run(services, shoes=runner.TEMPLATE_SHOES[:1])
        for condition in runner.TOE_LABEL_CONDITIONS:
            self.assertEqual(seen[condition],
                             (["lateral.png", "medial.png", "heel.png", "top.png"], self.guides[condition]))
        rows = {r["condition"]: r for r in self._rows()}
        expected = {"v2_base": prompt_variants.V2_BASE_PROMPT, "v2_toelabel": prompt_variants.V2_TOELABEL_PROMPT}
        for condition, prompt in expected.items():
            row = rows[condition]
            self.assertEqual(row["input_hashes"]["prompt"], hashlib.sha256(prompt.encode("utf-8")).hexdigest())
            self.assertEqual(row["model"], "gemini-nano-banana-2.1")
            self.assertEqual(row["settings"], {"image_size": "2K", "aspect_ratio": "2:3", "thinking_level": "HIGH",
                                               "temperature": 0, "max_output_tokens": 16384})

    def test_empty_replies_are_retried_twice(self):
        key = ("v2_toelabel", runner.TEMPLATE_SHOES[0])
        services = FakeServices(always_empty={key})
        self._run(services, shoes=runner.TEMPLATE_SHOES[:1])
        row = next(r for r in self._rows() if (r["condition"], r["shoe"]) == key)
        self.assertEqual((row["status"], row["empty_retries"], len(row["attempts"])), ("no_image", 2, 3))

    def test_only_this_experiment_sends_the_16384_token_limit(self):
        from unittest.mock import patch
        from config.gemini import CHAT_CONFIG

        sent = []

        class FakeSession:
            def send(self, parts, config=None):
                sent.append(config)
                return StepResponse()

        with patch.object(runner.engine, "new_session", lambda model: FakeSession()), \
             patch.object(runner.template_inputs, "build_parts", lambda *a: []):
            for condition in ("v2_top", "v2_base", "v2_toelabel"):
                runner.RealServices().generate(condition, [], self.guide, None)
        self.assertIsNone(sent[0])                       # 실험 4는 세션 기본값 그대로
        for config in sent[1:]:
            self.assertEqual(config.max_output_tokens, 16384)
            self.assertEqual((config.image_config.image_size, config.image_config.aspect_ratio), ("2K", "2:3"))
            self.assertEqual(config.thinking_config.thinking_level.value, "HIGH")
            self.assertEqual(config.temperature, 0)
            self.assertEqual(config.response_modalities, CHAT_CONFIG.response_modalities)
        self.assertIsNone(CHAT_CONFIG.max_output_tokens)   # 운영 기본값은 바꾸지 않는다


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

    def test_default_guide_stays_the_frame_the_earlier_experiments_used(self):
        """운영 기본 틀이 v2로 바뀌어도 실험 1~3의 기본 틀은 그대로다."""
        from unittest.mock import patch
        seen = []
        with patch.object(runner, "run_experiment", lambda photos, guide, *a, **k: seen.append(guide) or []), \
             patch.object(runner, "setup_logging", lambda *a, **k: None):
            runner.main(["--experiment", "heel_toe"])
        self.assertEqual(seen, [Path("inputs/guides/guideline_2x3.png")])


if __name__ == "__main__":
    unittest.main()
