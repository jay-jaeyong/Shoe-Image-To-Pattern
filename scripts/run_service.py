"""서비스 하나를 실행한다.

    python scripts/run_service.py color_pattern  --input inputs/photos/adidas_ORKETRO
    python scripts/run_service.py color_pattern_direct --input inputs/photos/adidas_ORKETRO
    python scripts/run_service.py sketch_pattern --input inputs/color_patterns/a_color.png
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts._common import (  # noqa: E402
    DEFAULT_GUIDE, SAFE_ERRORS, SERVICES, TWO_STEP_GUIDE, derive_label, missing_guide_message, describe_error, run_labels, setup_logging,
    timestamp_label,
)
from services import engine  # noqa: E402
from services.utils import images  # noqa: E402


def folder_source_labels(base: str, files: list[Path]) -> list[str]:
    """폴더 안 파일마다 유일한 레이블을 만든다.

    stem이 겹치지 않으면 기존과 같은 `{base}_{stem}` 형태를 쓴다. 같은 stem에
    확장자만 다른 파일이 있으면(`same.png`, `same.jpg`) 확장자를 덧붙여
    구분해서 서로 출력을 덮어쓰지 않게 한다.
    """
    stems = [f.stem for f in files]
    dupe_stems = {s for s in stems if stems.count(s) > 1}
    labels: list[str] = []
    for f in files:
        if f.stem in dupe_stems:
            label = f"{base}_{f.stem}_{f.suffix.lstrip('.')}"
        else:
            label = f"{base}_{f.stem}"
        # 확장자를 덧붙인 이름이 다른 파일의 stem과 겹칠 수 있다
        # (same.png, same.jpg, same_png.webp). 최종 집합에서 한 번 더 푼다.
        if label in labels:
            suffix = 2
            while f"{label}_{suffix}" in labels:
                suffix += 1
            label = f"{label}_{suffix}"
        labels.append(label)
    return labels


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="서비스 하나를 실행합니다.")
    parser.add_argument("service", choices=sorted(SERVICES))
    parser.add_argument("--input", required=True,
                        help="color_pattern(_direct)이면 inputs/photos/<신발>/, "
                             "sketch_pattern이면 컬러 패턴 파일 또는 폴더")
    parser.add_argument("--out", default="outputs")
    parser.add_argument("--label", default=None)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--guide", default=None,
                        help=f"기본: color_pattern은 {TWO_STEP_GUIDE}, color_pattern_direct는 {DEFAULT_GUIDE}")
    parser.add_argument("--verbose", "-v", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.guide is not None and not args.guide.strip():   # 생략은 None뿐이다
        parser.error("--guide에 빈 값을 줄 수 없습니다. 생략하면 서비스별 기본 틀을 씁니다.")
    setup_logging(args.verbose)
    if args.service != "sketch_pattern" and not _guide(args).is_file():
        print(f"[run_service] 실패: {missing_guide_message(_guide(args))}", file=sys.stderr)
        return 1
    try:
        return _run(args)
    except SAFE_ERRORS as exc:   # 로컬 입력 문제·정해진 안내는 키를 담지 않으므로 그대로 보여 준다
        print(f"[run_service] 실패: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - 원문 메시지·트레이스백은 키를 담을 수 있다
        print(f"[run_service] 실패: {describe_error(exc)}", file=sys.stderr)
        return 1


def _guide(args) -> Path:
    if args.guide is not None:
        return Path(args.guide)
    return TWO_STEP_GUIDE if args.service == "color_pattern" else DEFAULT_GUIDE


def _run(args) -> int:
    module = SERVICES[args.service]
    guide = _guide(args)
    source = Path(args.input)
    base = args.label or derive_label(source) or timestamp_label()

    # sketch_pattern은 컬러 패턴 파일 하나 또는 그것들이 든 폴더를 받는다.
    # 폴더면 안의 이미지 파일마다 한 번씩 돌린다. 파일 stem을 레이블에 넣지
    # 않으면 여러 장을 처리할 때 출력이 서로 덮어쓴다.
    if args.service == "sketch_pattern" and source.is_dir():
        files = images.list_image_files(source)
        if not files:
            raise FileNotFoundError(
                f"폴더에 지원하는 이미지 파일이 없습니다: {source}\n"
                f"지원 형식: {', '.join(images.SUPPORTED_EXTENSIONS)}"
            )
        sources = list(zip(files, folder_source_labels(base, files)))
    else:
        sources = [(source, base)]

    for file_path, file_base in sources:
        for label in run_labels(file_base, args.repeat):
            out = engine.RunOutput(Path(args.out), label)
            archive = engine.HistoryArchive()
            if args.service in ("color_pattern", "color_pattern_direct"):
                module.run(file_path, guide, out, archive)
            else:
                module.run(file_path, out, archive)
            out.save_final(text="", generated_images=[], chat_history=archive.all())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
