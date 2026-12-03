"""스크립트 공용 헬퍼."""

from __future__ import annotations

import logging
import sys
from datetime import datetime
from pathlib import Path

from services.color_pattern import service as color_pattern
from services.color_pattern.photo_input import MissingViewsError
from services.color_pattern_direct.background_cleanup import GuideOutlineError
from services.color_pattern_direct import service as color_pattern_direct
from services.sketch_pattern import service as sketch_pattern
from utils.logging_utils import StepFilter

SERVICES = {
    "color_pattern": color_pattern,
    "color_pattern_direct": color_pattern_direct,
    "sketch_pattern": sketch_pattern,
}

# 운영 기본 틀. scripts/make_guideline_v2.py가 만들고 Git에는 넣지 않는다.
DEFAULT_GUIDE = Path("inputs/guides/guideline_v2_2x3.png")
# 두 단계 color_pattern의 기본 틀. 그 프롬프트는 lateral을 왼쪽 반쪽에 두는 이 틀을 전제로 한다.
TWO_STEP_GUIDE = Path("inputs/guides/guideline_2x3.png")


# 로컬 입력 문제나 정해진 안내만 담는 오류. 키나 요청 내용을 담지 않으므로 CLI가 메시지를 그대로 보여 준다.
SAFE_ERRORS = (MissingViewsError, GuideOutlineError, color_pattern_direct.NoImageError)


def missing_guide_message(guide: Path) -> str:
    return (f"가이드라인 파일이 없습니다: {guide}\n"
            f"  uv run python scripts/make_guideline_v2.py로 기본 틀을 만들거나 --guide로 경로를 지정하세요.")


def describe_error(exc: Exception) -> str:
    """예외 종류, HTTP 상태, 요청 ID만 적는다. 원문 메시지는 키를 담을 수 있어 쓰지 않는다."""
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    request_id = getattr(exc, "request_id", None)
    if request_id is None:
        headers = getattr(getattr(exc, "response", None), "headers", None) or {}
        request_id = headers.get("x-request-id")
    text = f"{type(exc).__name__} (HTTP {status}, request id {request_id})"
    if exc.__cause__ is not None:   # 엔진의 재시도 끝 RuntimeError 뒤의 원래 오류
        text += f", 원인: {describe_error(exc.__cause__)}"
    return text


def setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s%(step_label)s] %(name)s - %(message)s",
        datefmt="%H:%M:%S",
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)
    handler.addFilter(StepFilter())
    logging.basicConfig(level=level, handlers=[handler])
    if not verbose:
        for name in ("google_genai", "google_genai.models", "httpx", "urllib3"):
            logging.getLogger(name).setLevel(logging.WARNING)


def derive_label(input_path: Path) -> str:
    """입력 경로에서 실행 레이블을 만든다."""
    path = Path(input_path)
    return path.name if path.is_dir() else path.stem


def run_labels(label: str, repeat: int) -> list[str]:
    """--repeat 1이면 접미사를 붙이지 않는다."""
    if repeat <= 1:
        return [label]
    return [f"{label}-{n}" for n in range(1, repeat + 1)]


def timestamp_label() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")
