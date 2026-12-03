"""전체 파이프라인: color_pattern_direct(바로 생성, Gemini) → sketch_pattern.

두 단계 color_pattern은 scripts/run_service.py color_pattern으로만 실행한다.

    python scripts/run_all.py --input inputs/photos/adidas_ORKETRO
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts._common import (  # noqa: E402
    DEFAULT_GUIDE, SAFE_ERRORS, derive_label, describe_error, missing_guide_message, run_labels, setup_logging, timestamp_label,
)
from services import engine  # noqa: E402
from services.color_pattern_direct import service as color_pattern_direct  # noqa: E402
from services.sketch_pattern import service as sketch_pattern  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="모든 서비스를 순서대로 실행합니다.")
    parser.add_argument("--input", required=True, help="inputs/photos/<신발>/")
    parser.add_argument("--out", default="outputs")
    parser.add_argument("--label", default=None)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--guide", default=str(DEFAULT_GUIDE))
    parser.add_argument("--verbose", "-v", action="store_true")
    return parser


class StageFailed(Exception):
    """파이프라인의 한 단계가 실패했다. 원래 오류는 __cause__에 있다."""

    def __init__(self, stage: str) -> None:
        super().__init__(stage)
        self.stage = stage


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.guide.strip():
        parser.error("--guide에 빈 값을 줄 수 없습니다. 생략하면 기본 틀을 씁니다.")
    setup_logging(args.verbose)
    # 로컬 파일 문제는 경로와 해결 방법을 그대로 보여 준다.
    shoe_dir = Path(args.input)
    if not shoe_dir.is_dir():
        print(f"[run_all] 실패: 신발 사진 폴더가 없거나 폴더가 아닙니다: {shoe_dir}\n"
              f"  inputs/photos/<신발>/ 폴더를 --input으로 주세요.", file=sys.stderr)
        return 1
    guide = Path(args.guide)
    if not guide.is_file():
        print(f"[run_all] 실패: {missing_guide_message(guide)}", file=sys.stderr)
        return 1
    try:
        return _run(args, guide)
    except SAFE_ERRORS as exc:   # 로컬 입력 문제·정해진 안내는 키를 담지 않으므로 그대로 보여 준다
        print(f"[run_all] 실패: {exc}", file=sys.stderr)
        return 1
    except StageFailed as exc:   # 원문 메시지·트레이스백은 키를 담을 수 있다
        print(f"[run_all] {exc.stage} 실패: {describe_error(exc.__cause__)}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - 원문 메시지·트레이스백은 키를 담을 수 있다
        print(f"[run_all] 실패: {describe_error(exc)}", file=sys.stderr)
        return 1


def _stage(name: str, run, *args):
    try:
        return run(*args)
    except SAFE_ERRORS:
        raise
    except Exception as exc:  # noqa: BLE001 - 단계 이름을 붙여 main에서 가린 채 보여 준다
        raise StageFailed(name) from exc


def _run(args, guide: Path) -> int:
    shoe_dir = Path(args.input)
    base = args.label or derive_label(shoe_dir) or timestamp_label()

    for label in run_labels(base, args.repeat):
        out = engine.RunOutput(Path(args.out), label)
        archive = engine.HistoryArchive()
        color_path = _stage("color_pattern_direct", color_pattern_direct.run, shoe_dir, guide, out, archive)
        _stage("sketch_pattern", sketch_pattern.run, color_path, out, archive)
        out.save_final(text="", generated_images=[], chat_history=archive.all())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
