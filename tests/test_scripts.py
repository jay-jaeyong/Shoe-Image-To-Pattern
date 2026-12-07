"""스크립트 인자 처리 테스트. API는 호출하지 않는다."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from scripts import _common, run_all, run_service
from services import engine


class LabelTest(unittest.TestCase):
    def test_repeat_one_has_no_suffix(self):
        self.assertEqual(_common.run_labels("shoe_v7", 1), ["shoe_v7"])

    def test_repeat_many_gets_numbered_suffixes(self):
        self.assertEqual(
            _common.run_labels("shoe_v7", 3),
            ["shoe_v7-1", "shoe_v7-2", "shoe_v7-3"],
        )

    def test_derive_label_uses_the_folder_name_for_a_directory(self):
        self.assertEqual(_common.derive_label(Path("inputs/photos/adidas_ORKETRO")),
                         "adidas_ORKETRO")

    def test_derive_label_uses_the_stem_for_a_file(self):
        self.assertEqual(_common.derive_label(Path("inputs/color_patterns/a_color.png")),
                         "a_color")


class RunServiceTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.color = self.tmp / "a_color.png"
        Image.new("RGB", (4, 4)).save(self.color)
        # 실제 inputs/guides(Git 제외)에 기대지 않도록 기본 틀을 임시 파일로 바꾼다.
        self.direct_guide, self.two_step_guide = self.tmp / "v2.png", self.tmp / "two_step.png"
        for path in (self.direct_guide, self.two_step_guide):
            Image.new("RGB", (4, 6)).save(path)
        for name, value in (("DEFAULT_GUIDE", self.direct_guide), ("TWO_STEP_GUIDE", self.two_step_guide)):
            patcher = patch.object(run_service, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_unknown_service_name_exits_nonzero(self):
        with self.assertRaises(SystemExit):
            run_service.main(["nope", "--input", str(self.color)])

    def test_color_pattern_direct_runs_with_the_guide_and_archive(self):
        calls = []
        fake = type("M", (), {"run": staticmethod(
            lambda shoe_dir, guide, out, archive=None: calls.append((shoe_dir, guide, archive is not None)))})
        with patch.object(run_service, "SERVICES", {"color_pattern_direct": fake}):
            run_service.main([
                "color_pattern_direct", "--input", str(self.tmp),
                "--out", str(self.tmp / "outputs"), "--guide", str(self.color),
            ])
        self.assertEqual(calls, [(self.tmp, self.color, True)])

    def test_default_guide_depends_on_the_service(self):
        """두 단계 color_pattern 프롬프트는 lateral을 왼쪽에 두는 예전 틀을 전제로 한다.
        --guide가 없으면 그 틀을, 바로 생성은 v2 틀을 쓴다."""
        calls = []
        fake = type("M", (), {"run": staticmethod(
            lambda shoe_dir, guide, out, archive=None: calls.append(guide))})
        with patch.object(run_service, "SERVICES", {"color_pattern": fake, "color_pattern_direct": fake}):
            for name in ("color_pattern", "color_pattern_direct"):
                run_service.main([name, "--input", str(self.tmp), "--out", str(self.tmp / "outputs")])
        self.assertEqual(calls, [self.two_step_guide, self.direct_guide])

    def test_the_service_default_guides_are_the_common_constants(self):
        self.assertEqual(_common.TWO_STEP_GUIDE, Path("inputs/guides/guideline_2x3.png"))
        self.assertEqual(_common.DEFAULT_GUIDE, Path("inputs/guides/guideline_v2_2x3.png"))

    def test_color_pattern_direct_is_a_registered_service(self):
        self.assertIn("color_pattern_direct", _common.SERVICES)

    def test_there_is_no_provider_option(self):
        """운영 실행은 Gemini만 쓴다 (R2). OpenAI 경로는 실험 재현용으로만 남는다."""
        for name in ("color_pattern_direct", "color_pattern", "sketch_pattern"):
            with self.assertRaises(SystemExit):
                run_service.main([name, "--input", str(self.tmp), "--provider", "openai"])

    def test_a_failure_prints_only_type_status_and_request_id(self):
        import contextlib
        import io

        def boom(*args, **kwargs):
            exc = RuntimeError("Incorrect API key provided: sk-secret")
            exc.status_code, exc.request_id = 401, "req_9"
            raise exc

        fake = type("M", (), {"run": staticmethod(boom)})
        buf = io.StringIO()
        with patch.object(run_service, "SERVICES", {"color_pattern_direct": fake}), \
             contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = run_service.main(["color_pattern_direct", "--input", str(self.tmp),
                                     "--out", str(self.tmp / "outputs")])
        self.assertNotEqual(code, 0)
        for part in ("RuntimeError", "401", "req_9"):
            self.assertIn(part, buf.getvalue())
        self.assertNotIn("sk-secret", buf.getvalue())

    def test_a_missing_guide_file_is_named_for_the_colour_services(self):
        import contextlib
        import io
        fake = type("M", (), {"run": staticmethod(lambda *a, **k: self.fail("가이드 확인 전에 부르면 안 된다"))})
        for name in ("color_pattern", "color_pattern_direct"):
            buf = io.StringIO()
            with patch.object(run_service, "SERVICES", {name: fake}), \
                 contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                code = run_service.main([name, "--input", str(self.tmp), "--out", str(self.tmp / "outputs"),
                                         "--guide", str(self.tmp / "none.png")])
            self.assertNotEqual(code, 0)
            self.assertIn(str(self.tmp / "none.png"), buf.getvalue())
            self.assertIn("make_guideline_v2.py", buf.getvalue())

    def test_safe_local_failures_are_printed_as_is(self):
        import contextlib
        import io
        from services.color_pattern_direct import service as direct
        from services.color_pattern_direct.background_cleanup import GuideOutlineError

        for exc in (direct.NoImageError(), GuideOutlineError("가이드라인에서 외곽선을 찾지 못했습니다.")):
            def boom(*args, **kwargs):
                raise exc
            buf = io.StringIO()
            with patch.object(run_service, "SERVICES", {"color_pattern_direct": type("M", (), {"run": staticmethod(boom)})}), \
                 contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                code = run_service.main(["color_pattern_direct", "--input", str(self.tmp),
                                         "--out", str(self.tmp / "outputs"), "--guide", str(self.color)])
            self.assertNotEqual(code, 0)
            self.assertIn(str(exc), buf.getvalue())

    def test_an_explicitly_empty_guide_is_rejected(self):
        with patch.object(run_service, "SERVICES", {"color_pattern_direct": object()}):
            for value in ("", "  "):
                with self.assertRaises(SystemExit):
                    run_service.main(["color_pattern_direct", "--input", str(self.tmp), "--guide", value])

    def test_a_missing_view_is_named_in_the_cli_output(self):
        """입력 검증 오류는 키를 담지 않으므로 메시지를 그대로 보여 준다 (R4)."""
        import contextlib
        import io

        shoe = self.tmp / "shoe"
        shoe.mkdir()
        for name in ("lateral", "medial"):
            Image.new("RGB", (4, 4)).save(shoe / f"{name}.png")
        buf = io.StringIO()
        with patch.object(engine, "new_session", side_effect=AssertionError("API 호출 전에 실패해야 한다")), \
             contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = run_service.main(["color_pattern_direct", "--input", str(shoe),
                                     "--out", str(self.tmp / "outputs")])
        self.assertNotEqual(code, 0)
        self.assertIn("heel, top", buf.getvalue())

    def test_sketch_pattern_runs_once_per_repeat(self):
        calls = []
        with patch.object(run_service, "SERVICES", {
            "sketch_pattern": type("M", (), {
                "run": staticmethod(lambda path, out, archive=None: calls.append(out) or path)
            })
        }):
            run_service.main([
                "sketch_pattern", "--input", str(self.color),
                "--out", str(self.tmp / "outputs"), "--repeat", "2",
            ])
        self.assertEqual(len(calls), 2)

    def test_sketch_pattern_input_folder_runs_once_per_image_file(self):
        """폴더를 넘기면 그 안의 이미지 파일마다 실행하고, 출력 레이블이
        서로 덮어쓰지 않아야 한다."""
        folder = self.tmp / "color_patterns"
        folder.mkdir()
        Image.new("RGB", (4, 4)).save(folder / "a_color.png")
        Image.new("RGB", (4, 4)).save(folder / "b_color.png")

        received_paths = []
        received_labels = []
        with patch.object(run_service, "SERVICES", {
            "sketch_pattern": type("M", (), {
                "run": staticmethod(lambda path, out, archive=None: (
                    received_paths.append(path),
                    received_labels.append(out.run_dir.name),
                    path,
                )[-1])
            })
        }):
            run_service.main([
                "sketch_pattern", "--input", str(folder),
                "--out", str(self.tmp / "outputs"),
            ])

        self.assertEqual(len(received_paths), 2)
        self.assertEqual(
            {p.name for p in received_paths}, {"a_color.png", "b_color.png"},
        )
        self.assertEqual(len(set(received_labels)), 2, received_labels)

    def test_sketch_pattern_input_folder_keeps_stem_label_when_no_collision(self):
        """stem이 겹치지 않는 흔한 경우엔 레이블이 지금과 같아야 한다."""
        folder = self.tmp / "color_patterns"
        folder.mkdir()
        Image.new("RGB", (4, 4)).save(folder / "a_color.png")

        received_labels = []
        with patch.object(run_service, "SERVICES", {
            "sketch_pattern": type("M", (), {
                "run": staticmethod(lambda path, out, archive=None: (
                    received_labels.append(out.run_dir.name), path,
                )[-1])
            })
        }):
            run_service.main([
                "sketch_pattern", "--input", str(folder),
                "--out", str(self.tmp / "outputs"), "--label", "batch",
            ])

        self.assertEqual(received_labels, ["batch_a_color"])

    def test_sketch_pattern_input_folder_disambiguates_same_stem_different_ext(self):
        """같은 stem에 확장자만 다른 파일들이 서로 출력을 덮어쓰던 결함."""
        folder = self.tmp / "color_patterns"
        folder.mkdir()
        Image.new("RGB", (4, 4)).save(folder / "same.png")
        Image.new("RGB", (4, 4)).save(folder / "same.jpg")

        received_paths = []
        received_labels = []
        with patch.object(run_service, "SERVICES", {
            "sketch_pattern": type("M", (), {
                "run": staticmethod(lambda path, out, archive=None: (
                    received_paths.append(path),
                    received_labels.append(out.run_dir.name),
                    path,
                )[-1])
            })
        }):
            run_service.main([
                "sketch_pattern", "--input", str(folder),
                "--out", str(self.tmp / "outputs"), "--label", "batch",
            ])

        self.assertEqual(len(received_paths), 2)
        self.assertEqual(len(set(received_labels)), 2, received_labels)


    def test_sketch_pattern_input_folder_labels_are_unique_across_synthesis(self):
        """확장자를 덧붙인 레이블이 다른 파일의 stem과 겹칠 수 있다.

        same.png는 same.jpg와 겹쳐 batch_same_png가 되고, stem이 고유한
        same_png.webp도 batch_same_png가 되어 뒤 실행이 앞 실행을 덮어썼다.
        """
        folder = self.tmp / "color_patterns"
        folder.mkdir()
        for name in ("same.png", "same.jpg", "same_png.webp"):
            Image.new("RGB", (4, 4)).save(folder / name)

        received_labels = []
        with patch.object(run_service, "SERVICES", {
            "sketch_pattern": type("M", (), {
                "run": staticmethod(lambda path, out, archive=None: (
                    received_labels.append(out.run_dir.name), path,
                )[-1])
            })
        }):
            run_service.main([
                "sketch_pattern", "--input", str(folder),
                "--out", str(self.tmp / "outputs"), "--label", "batch",
            ])

        self.assertEqual(len(received_labels), 3)
        self.assertEqual(len(set(received_labels)), 3, received_labels)


class RunAllTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.shoe = self.tmp / "shoe"
        self.shoe.mkdir()
        Image.new("RGB", (4, 4)).save(self.shoe / "lateral.png")
        self.default_guide = self.tmp / "default_guide.png"   # 실제 inputs/에 기대지 않는다
        Image.new("RGB", (4, 6)).save(self.default_guide)
        patcher = patch.object(run_all, "DEFAULT_GUIDE", self.default_guide)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _run_all(self, argv, **patches):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.ExitStack() as stack:
            for name, value in patches.items():
                stack.enter_context(patch.object(run_all, name, value))
            stack.enter_context(contextlib.redirect_stdout(buf))
            stack.enter_context(contextlib.redirect_stderr(buf))
            code = run_all.main(argv)
        return code, buf.getvalue()

    def test_a_missing_guide_names_the_path_and_how_to_make_it(self):
        missing = self.tmp / "none.png"
        code, text = self._run_all(["--input", str(self.shoe), "--out", str(self.tmp / "outputs"),
                                    "--guide", str(missing)],
                                   color_pattern_direct=type("M", (), {"run": staticmethod(
                                       lambda *a, **k: self.fail("가이드 확인 전에 서비스를 부르면 안 된다"))}))
        self.assertNotEqual(code, 0)
        self.assertIn(str(missing), text)
        self.assertIn("make_guideline_v2.py", text)
        self.assertIn("--guide", text)

    def test_an_explicitly_empty_guide_is_rejected(self):
        for value in ("", "  "):
            with self.assertRaises(SystemExit):
                run_all.main(["--input", str(self.shoe), "--guide", value])

    def test_a_missing_or_non_directory_input_is_named(self):
        for bad in (self.tmp / "none", self.default_guide):
            code, text = self._run_all(["--input", str(bad), "--out", str(self.tmp / "outputs")],
                                       color_pattern_direct=type("M", (), {"run": staticmethod(
                                           lambda *a, **k: self.fail("입력 확인 전에 부르면 안 된다"))}))
            self.assertNotEqual(code, 0)
            self.assertIn(str(bad), text)

    def test_no_image_after_all_attempts_is_printed_as_is(self):
        from services.color_pattern_direct import service as direct

        def boom(*args, **kwargs):
            raise direct.NoImageError()

        code, text = self._run_all(["--input", str(self.shoe), "--out", str(self.tmp / "outputs")],
                                   color_pattern_direct=type("M", (), {"run": staticmethod(boom)}))
        self.assertNotEqual(code, 0)
        self.assertIn(direct.NoImageError.MESSAGE, text)

    def test_a_redacted_failure_names_the_stage_that_failed(self):
        produced = self.tmp / "produced.png"
        Image.new("RGB", (4, 4)).save(produced)
        guide = self.tmp / "guide.png"
        Image.new("RGB", (4, 4)).save(guide)

        def boom(*args, **kwargs):
            exc = RuntimeError("Incorrect API key provided: sk-secret")
            exc.status_code, exc.request_id = 500, "req_7"
            raise exc

        code, text = self._run_all(
            ["--input", str(self.shoe), "--out", str(self.tmp / "outputs"), "--guide", str(guide)],
            color_pattern_direct=type("M", (), {"run": staticmethod(lambda *a, **k: produced)}),
            sketch_pattern=type("M", (), {"run": staticmethod(boom)}))
        self.assertNotEqual(code, 0)
        self.assertIn("sketch_pattern", text)
        self.assertIn("req_7", text)
        self.assertNotIn("sk-secret", text)

    def test_a_missing_view_is_named_and_other_errors_are_redacted(self):
        import contextlib
        import io

        buf = io.StringIO()
        with patch.object(engine, "new_session", side_effect=AssertionError("API 호출 전에 실패해야 한다")), \
             contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = run_all.main(["--input", str(self.shoe), "--out", str(self.tmp / "outputs")])
        self.assertNotEqual(code, 0)
        self.assertIn("medial, heel, top", buf.getvalue())

        def boom(*args, **kwargs):
            exc = RuntimeError("Incorrect API key provided: sk-secret")
            exc.status_code, exc.request_id = 401, "req_9"
            raise exc

        buf = io.StringIO()
        with patch.object(run_all, "color_pattern_direct", type("M", (), {"run": staticmethod(boom)})), \
             contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = run_all.main(["--input", str(self.shoe), "--out", str(self.tmp / "outputs")])
        self.assertNotEqual(code, 0)
        for part in ("RuntimeError", "401", "req_9"):
            self.assertIn(part, buf.getvalue())
        self.assertNotIn("sk-secret", buf.getvalue())

    def test_pipeline_is_color_pattern_direct_then_sketch_pattern(self):
        """전체 파이프라인은 바로 생성 → 스케치다 (R1). 서비스 간 핸드오프는 파일이다."""
        produced = self.tmp / "produced.png"
        Image.new("RGB", (4, 4)).save(produced)
        calls = []

        fake_direct = type("M", (), {"run": staticmethod(
            lambda shoe_dir, guide, out, archive=None: calls.append(("direct", shoe_dir, guide)) or produced)})
        fake_sp = type("M", (), {"run": staticmethod(
            lambda path, out, archive=None: calls.append(("sketch", path)) or path)})

        with patch.object(run_all, "color_pattern_direct", fake_direct), \
             patch.object(run_all, "sketch_pattern", fake_sp):
            run_all.main(["--input", str(self.shoe), "--out", str(self.tmp / "outputs")])

        self.assertEqual(calls, [("direct", self.shoe, self.default_guide), ("sketch", produced)])

    def test_the_pipeline_default_guide_is_the_common_default(self):
        import importlib
        self.assertEqual(importlib.reload(run_all).DEFAULT_GUIDE, _common.DEFAULT_GUIDE)


if __name__ == "__main__":
    unittest.main()
