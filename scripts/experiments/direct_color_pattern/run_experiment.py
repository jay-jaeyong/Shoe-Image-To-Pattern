"""명세서 없는 바로 생성 실험 실행기 (2026-11-30).

조건 3개 × 신발 5종 × 4회 = 60장을 만든다.
  upgraded       업그레이드된 color_pattern (명세서는 신발마다 한 번 만들어 4회에 재사용)
  direct_google  color_pattern_direct, gemini-nano-banana-2.1
  direct_openai  color_pattern_direct, gpt-image-2.6-sunburst

결과: outputs/experiments/2026-11-30_direct/<조건>/<신발>/run_<n>.png
기록: 같은 폴더의 runs.jsonl (실행마다 한 줄)

이미 있는 run_<n>.png는 건너뛰므로 중간에 멈춰도 다시 돌리면 이어서 한다.
품질 실패는 다시 만들지 않는다. 이미지가 오지 않은 응답만 한 번 더 요청한다.
스케치 단계와 Batch API는 쓰지 않는다.

    uv run python scripts/experiments/direct_color_pattern/run_experiment.py [--conditions upgraded direct_google]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from config.gemini import IMAGE_CONFIG, THINKING_CONFIG  # noqa: E402
from scripts._common import DEFAULT_GUIDE, describe_error, setup_logging  # noqa: E402
from services import engine, openai_images  # noqa: E402
from services.color_pattern import photo_input, step_1_part_survey, step_2_pattern_unfold  # noqa: E402
from services.color_pattern import service as color_pattern  # noqa: E402
from services.color_pattern.prompts import PATTERN_UNFOLD_PROMPT  # noqa: E402
from services.color_pattern_direct import service as direct  # noqa: E402
from services.color_pattern.schema import Survey  # noqa: E402
from services.color_pattern_direct.prompts import DIRECT_UNFOLD_PROMPT  # noqa: E402
from services.utils import images  # noqa: E402

CONDITIONS = ("upgraded", "direct_google", "direct_openai")
SHOES = (
    "asics_gel_kayano_14",
    "nike_air_max_95_big_bubble",
    "adidas_liteblaze",
    "nike_shox_ride_2",
    "asics_GEL_SONOMA",
)
RUNS = 4
OUT_DIR = Path("outputs/experiments/2026-11-30_direct")
PHOTOS_ROOT = Path("inputs/photos")

GEMINI_SETTINGS = {
    "image_size": IMAGE_CONFIG.image_size,
    "aspect_ratio": IMAGE_CONFIG.aspect_ratio,
    "thinking_level": THINKING_CONFIG.thinking_level.value,
    "temperature": 0,
}
OPENAI_SETTINGS = {
    "size": openai_images.SIZE,
    "quality": openai_images.QUALITY,
    "complexity": openai_images.COMPLEXITY,
}


class _Recorder:
    """세션의 send를 그대로 넘기고 마지막 응답을 남긴다. 스텝 함수가 text나
    images만 돌려줘도 토큰 사용량을 읽을 수 있게 한다."""

    def __init__(self, session) -> None:
        self._session = session
        self.last: engine.StepResponse | None = None

    def send(self, parts, config=None):
        self.last = self._session.send(parts, config=config)
        return self.last


class RealServices:
    """실제 API를 부른다. 테스트는 같은 두 메서드를 가진 가짜를 넘긴다."""

    def survey(self, photos) -> tuple[str, dict]:
        recorder = _Recorder(engine.new_session(color_pattern.SURVEY_MODEL))
        text = step_1_part_survey.run(recorder, photos)
        return text, recorder.last.usage

    def generate(self, condition, photos, guide_path, survey_text) -> engine.StepResponse:
        if condition == "upgraded":
            recorder = _Recorder(engine.new_session(color_pattern.UNFOLD_MODEL))
            step_2_pattern_unfold.run(recorder, photos, guide_path, survey_text)
            return recorder.last
        provider = {"direct_google": "google", "direct_openai": "openai"}[condition]
        return direct.generate(photos, guide_path, provider)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _view_name(label: str) -> str:
    return next(name for name, view_label in photo_input.VIEW_LABELS if view_label == label)


def _describe(condition: str, photos, guide_path: Path, survey_text: str | None) -> dict:
    """모델 이름, 생성 설정, 입력 해시."""
    sent = photo_input.unfold_photos(photos)
    if condition == "upgraded":
        model = {"survey": color_pattern.SURVEY_MODEL, "unfold": color_pattern.UNFOLD_MODEL}
        settings, prompt = GEMINI_SETTINGS, PATTERN_UNFOLD_PROMPT
    elif condition == "direct_google":
        model, settings, prompt = direct.MODEL, GEMINI_SETTINGS, DIRECT_UNFOLD_PROMPT
    else:
        model, settings = openai_images.MODEL, OPENAI_SETTINGS
        prompt = direct.prompt_for("openai", photos)

    hashes = {_view_name(label): _sha(Path(path).read_bytes()) for label, path in sent}
    hashes["guide"] = _sha(Path(guide_path).read_bytes())
    hashes["prompt"] = _sha(prompt.encode("utf-8"))
    if survey_text is not None:
        hashes["survey"] = _sha(survey_text.encode("utf-8"))
    return {"model": model, "settings": settings, "input_hashes": hashes}


def _survey_for(shoe_dir: Path, photos, services) -> tuple[str, dict | None]:
    """신발마다 명세서를 한 번만 만든다. 다시 돌릴 때도 저장된 것을 쓴다.

    사용량을 명세서와 함께 저장해, 명세서를 만든 뒤 멈췄다가 다시 돌려도
    사용량이 기록에 한 번은 남게 한다.
    """
    path = shoe_dir / "survey.json"
    if path.exists():
        cached = json.loads(path.read_text(encoding="utf-8"))
        try:
            Survey.model_validate_json(cached["survey"])
        except ValueError as exc:
            raise ValueError(f"저장된 명세서가 Survey 스키마에 맞지 않습니다: {path}") from exc
        return cached["survey"], cached.get("usage")
    text, usage = services.survey(photos)
    shoe_dir.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"survey": text, "usage": usage}, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return text, usage


def _read_rows(log_path: Path) -> list[dict]:
    if not log_path.exists():
        return []
    return [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line]


def _sum_usage(first: dict, second: dict) -> dict:
    keys = list(dict.fromkeys([*first, *second]))
    return {k: (first.get(k) or 0) + (second.get(k) or 0) for k in keys}


def run_experiment(
    photos_root: Path,
    guide_path: Path,
    out_dir: Path,
    services,
    conditions=CONDITIONS,
    shoes=SHOES,
    runs: int = RUNS,
    rerun_empty: bool = False,
) -> list[Path]:
    """저장된(또는 이미 있던) run_<n>.png 경로 목록을 돌려준다.

    재요청 뒤에도 이미지가 없던 회차(status "no_image")는 다시 돌려도 건너뛴다.
    rerun_empty=True일 때만 다시 요청한다.
    """
    images.load(guide_path)   # 첫 유료 요청 전에 가이드 경로를 확인한다
    conditions = tuple(dict.fromkeys(conditions))   # 같은 조건을 두 번 돌리지 않는다
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "runs.jsonl"
    rows = _read_rows(log_path)
    last_status = {(r["condition"], r["shoe"], r["run"]): r.get("status") for r in rows}
    paths: list[Path] = []

    def log(row: dict) -> None:
        with log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    for condition in conditions:
        for shoe in shoes:
            photos = photo_input.resolve(Path(photos_root) / shoe)
            shoe_dir = out_dir / condition / shoe
            pending = []
            for n in range(1, runs + 1):
                if (shoe_dir / f"run_{n}.png").exists():
                    paths.append(shoe_dir / f"run_{n}.png")
                elif rerun_empty or last_status.get((condition, shoe, n)) != "no_image":
                    pending.append(n)
            if not pending:
                continue

            survey_text, survey_usage = (None, None)
            if condition == "upgraded":
                survey_text, survey_usage = _survey_for(shoe_dir, photos, services)
                survey_hash = _sha(survey_text.encode("utf-8"))
                if any(r["condition"] == condition and r["shoe"] == shoe and "survey_usage" in r
                       and r.get("input_hashes", {}).get("survey") == survey_hash for r in rows):
                    survey_usage = None   # 이미 기록했다

            for n in pending:
                identity = {"condition": condition, "shoe": shoe, "run": n}
                described = _describe(condition, photos, guide_path, survey_text)
                start = time.monotonic()
                retries, usage = 0, {}
                try:
                    response = services.generate(condition, photos, guide_path, survey_text)
                    usage = response.usage
                    if not response.images:
                        retries = 1
                        response = services.generate(condition, photos, guide_path, survey_text)
                        usage = _sum_usage(usage, response.usage)
                except Exception as exc:
                    # 원문 메시지는 키나 요청 내용을 담을 수 있어 예외 종류만 남긴다.
                    # 앞선 빈 응답의 사용량과 재요청 횟수는 이미 쓴 비용이라 남긴다.
                    log({**identity, "status": "error", "error": type(exc).__name__, **described,
                         "usage": usage, "seconds": round(time.monotonic() - start, 2),
                         "empty_retries": retries, "image": None})
                    raise
                seconds = round(time.monotonic() - start, 2)

                image_path = shoe_dir / f"run_{n}.png"
                if response.images:
                    shoe_dir.mkdir(parents=True, exist_ok=True)
                    response.images[0].save(image_path)
                    paths.append(image_path)

                row = {**identity, "status": "ok" if response.images else "no_image",
                       **described,
                       "usage": usage, "seconds": seconds,
                       "empty_retries": retries,
                       "image": str(image_path) if response.images else None}
                if survey_usage is not None:
                    # 명세서를 만든 사용량은 한 번만 적는다 (나머지 회차는 재사용).
                    row["survey_usage"], survey_usage = survey_usage, None
                log(row)
                rows.append(row)
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="바로 생성 실험을 돌립니다 (유료 API 호출).")
    parser.add_argument("--conditions", nargs="+", choices=CONDITIONS, default=list(CONDITIONS))
    parser.add_argument("--guide", default=str(DEFAULT_GUIDE))
    parser.add_argument("--rerun-empty", action="store_true",
                        help="재요청 뒤에도 이미지가 없던 회차를 다시 요청합니다")
    args = parser.parse_args(argv)
    setup_logging()
    try:
        paths = run_experiment(PHOTOS_ROOT, Path(args.guide), OUT_DIR, RealServices(),
                               conditions=args.conditions, rerun_empty=args.rerun_empty)
    except Exception as exc:  # noqa: BLE001 - 원문 메시지·트레이스백은 키를 담을 수 있다
        print(f"[run_experiment] 실패: {describe_error(exc)}", file=sys.stderr)
        return 1
    print(f"{len(paths)}장 → {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
