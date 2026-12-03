"""명세서 없는 바로 생성 실험 실행기 (2026-11-30).

조건 3개 × 신발 5종 × 4회 = 60장을 만든다.
  upgraded       업그레이드된 color_pattern (명세서는 신발마다 한 번 만들어 4회에 재사용)
  direct_google  color_pattern_direct, gemini-nano-banana-2.1
  direct_openai  color_pattern_direct, gpt-image-2.6-sunburst

결과: outputs/experiments/2026-11-30_direct/<조건>/<신발>/run_<n>.png
기록: 같은 폴더의 runs.jsonl (실행마다 한 줄)

후속 실험(2026-12-01, --experiment heel_toe)은 direct_google과 같은 모델·설정·입력에
프롬프트만 바꾼 두 조건(heel_strict, toe_stop)을 outputs/experiments/2026-12-01_heel_toe/에
만든다. 대조군은 새로 만들지 않고 2026-11-30의 direct_google 20장을 control/로 복사한다
(--copy-control).

실험 3(--experiment template_top)은 틀(current·open) × top 사진(notop·top) 네 조건을 신발 8종 ×
2회로 outputs/experiments/template_top/에 만든다. heel은 inputs/crops/<신발>/의 자른 반쪽 두 장이고,
top 조건은 같은 폴더의 top.png를 더한다.

이미 있는 run_<n>.png는 건너뛰므로 중간에 멈춰도 다시 돌리면 이어서 한다.
품질 실패는 다시 만들지 않는다. 이미지가 오지 않은 응답만 한 번 더 요청한다.
스케치 단계와 Batch API는 쓰지 않는다.

    uv run python scripts/experiments/direct_color_pattern/run_experiment.py [--conditions upgraded direct_google]
    uv run python scripts/experiments/direct_color_pattern/run_experiment.py --experiment heel_toe --copy-control
    uv run python scripts/experiments/direct_color_pattern/run_experiment.py --experiment heel_toe
    uv run python scripts/experiments/direct_color_pattern/run_experiment.py --experiment template_top
    uv run python scripts/experiments/direct_color_pattern/run_experiment.py --experiment v2_template

실험 4(v2_template)는 반전 틀(mirror_top)과 v2 틀(v2_top)을 신발 8종 × 2회로
outputs/experiments/v2_template/에 만든다. inputs/photos의 lateral·medial·heel·top을 그대로 보내고,
빈 이미지 응답은 최대 2회 다시 요청한다.

실험 5(toe_label)는 v2 틀(v2_base)과 토캡 절개 라벨 틀(v2_toelabel)을 같은 입력으로 신발 8종 × 2회
outputs/experiments/toe_label/에 만든다. 이 실험의 호출에만 max_output_tokens=16384를 준다
(TOE_LABEL_CONFIG, 운영 설정은 그대로). 빈 이미지 응답은 최대 2회 다시 요청한다.

    uv run python scripts/experiments/direct_color_pattern/run_experiment.py --experiment toe_label

시도마다(attempts) 종료 사유, 응답 텍스트, 이미지 수, 토큰 사용량, 소요 시간을 남긴다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from config.gemini import CHAT_CONFIG, IMAGE_CONFIG, THINKING_CONFIG  # noqa: E402
from scripts._common import describe_error, setup_logging  # noqa: E402
from services import engine, openai_images  # noqa: E402
from services.color_pattern import photo_input, step_1_part_survey, step_2_pattern_unfold  # noqa: E402
from services.color_pattern import service as color_pattern  # noqa: E402
from services.color_pattern.prompts import PATTERN_UNFOLD_PROMPT  # noqa: E402
from services.color_pattern_direct import service as direct  # noqa: E402
from scripts.experiments.direct_color_pattern import template_inputs  # noqa: E402
from scripts.experiments.direct_color_pattern.prompt_variants import (  # noqa: E402
    BASE_DIRECT_PROMPT, HEEL_HALVES_PROMPT, HEEL_HALVES_TOP_PROMPT, HEEL_STRICT_PROMPT, MIRROR_TOP_PROMPT, TOE_STOP_PROMPT,
    V2_BASE_PROMPT, V2_TOELABEL_PROMPT, V2_TOP_PROMPT,
)
from services.color_pattern.schema import Survey  # noqa: E402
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

# 후속 실험 (2026-12-01): direct_google과 같은 설정, 프롬프트만 다르다.
HEEL_TOE_CONDITIONS = ("heel_strict", "toe_stop")
HEEL_TOE_DIR = Path("outputs/experiments/2026-12-01_heel_toe")
CONTROL = "control"   # 2026-11-30 direct_google을 복사한 대조군 (새로 생성하지 않음)
# 실험 3 (template_top): 틀 × top 사진. 모델·설정은 direct_google과 같다.
TEMPLATE_TOP_CONDITIONS = ("current_notop", "current_top", "open_notop", "open_top")
TEMPLATE_DIR = Path("outputs/experiments/template_top")
TEMPLATE_SHOES = SHOES + ("adidas_adistar_XLG_2", "asics_GEL-NYC", "nike_zoom_vomero_5")
TEMPLATE_RUNS = 2
OPEN_GUIDE = Path("inputs/guides/guideline_2x3_open.png")
CROPS_ROOT = Path("inputs/crops")
TEMPLATE_PROMPTS = {
    "current_notop": HEEL_HALVES_PROMPT, "current_top": HEEL_HALVES_TOP_PROMPT,
    "open_notop": HEEL_HALVES_PROMPT, "open_top": HEEL_HALVES_TOP_PROMPT,
}

# 실험 4 (v2_template): 반전 틀과 v2 틀. inputs/photos의 lateral·medial·heel·top을 그대로 보낸다.
V2_CONDITIONS = ("mirror_top", "v2_top")
V2_DIR = Path("outputs/experiments/v2_template")
V2_GUIDES = {
    "mirror_top": Path("inputs/guides/guideline_2x3_mirror.png"),
    "v2_top": Path("inputs/guides/guideline_v2_2x3.png"),
}
V2_PROMPTS = {"mirror_top": MIRROR_TOP_PROMPT, "v2_top": V2_TOP_PROMPT}

# 실험 5 (toe_label): 실험 4의 v2_top과 같은 입력, 틀과 프롬프트만 다르다 (R62).
TOE_LABEL_CONDITIONS = ("v2_base", "v2_toelabel")
TOE_LABEL_DIR = Path("outputs/experiments/toe_label")
TOE_LABEL_GUIDES = {
    "v2_base": Path("inputs/guides/guideline_v2_2x3.png"),
    "v2_toelabel": Path("inputs/guides/guideline_v2_2x3_toe.png"),
}
TOE_LABEL_PROMPTS = {"v2_base": V2_BASE_PROMPT, "v2_toelabel": V2_TOELABEL_PROMPT}
MAX_OUTPUT_TOKENS = 16384
# 이 실험의 호출에만 쓰는 설정 (R66). 세션 기본값(CHAT_CONFIG)에 출력 토큰 한도만 더한다.
TOE_LABEL_CONFIG = CHAT_CONFIG.model_copy(update={"max_output_tokens": MAX_OUTPUT_TOKENS})
CALL_CONFIGS = {condition: TOE_LABEL_CONFIG for condition in TOE_LABEL_CONDITIONS}

# inputs/photos의 lateral·medial·heel·top을 그대로 보내는 조건 (실험 4·5)
SIDE_HEEL_TOP_PROMPTS = {**V2_PROMPTS, **TOE_LABEL_PROMPTS}
# 라벨·이미지 쌍을 직접 조립해 Gemini 세션으로 보내는 조건 (실험 3·4·5)
LABELED_PROMPTS = {**TEMPLATE_PROMPTS, **SIDE_HEEL_TOP_PROMPTS}
# 빈 이미지 응답을 다시 요청하는 최대 횟수. 실험 4·5는 2회다 (R58, R66).
EMPTY_RETRIES = {condition: 2 for condition in SIDE_HEEL_TOP_PROMPTS}

# 이름 → (출력 폴더, 조건, 신발, 회차)
EXPERIMENTS = {
    "direct": (OUT_DIR, CONDITIONS, SHOES, RUNS),
    "heel_toe": (HEEL_TOE_DIR, HEEL_TOE_CONDITIONS, SHOES, RUNS),
    "template_top": (TEMPLATE_DIR, TEMPLATE_TOP_CONDITIONS, TEMPLATE_SHOES, TEMPLATE_RUNS),
    "v2_template": (V2_DIR, V2_CONDITIONS, TEMPLATE_SHOES, 2),
    "toe_label": (TOE_LABEL_DIR, TOE_LABEL_CONDITIONS, TEMPLATE_SHOES, 2),
}
# Gemini 바로 생성 조건마다 보내는 프롬프트.
GOOGLE_DIRECT_PROMPTS = {
    "direct_google": BASE_DIRECT_PROMPT,
    "heel_strict": HEEL_STRICT_PROMPT,
    "toe_stop": TOE_STOP_PROMPT,
}
PHOTOS_ROOT = Path("inputs/photos")
# 실험 1~3의 기본 틀. 운영 기본 틀(scripts/_common.DEFAULT_GUIDE)이 v2로 바뀌어도 그대로다.
EXPERIMENT_GUIDE = Path("inputs/guides/guideline_2x3.png")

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
        if condition in LABELED_PROMPTS:
            session = engine.new_session(direct.MODEL)
            return session.send(template_inputs.build_parts(photos, guide_path, LABELED_PROMPTS[condition]),
                                config=CALL_CONFIGS.get(condition))
        if condition in GOOGLE_DIRECT_PROMPTS:
            return direct.generate(photos, guide_path, "google",
                                   prompt=GOOGLE_DIRECT_PROMPTS[condition])
        return direct.generate(photos, guide_path, "openai", prompt=BASE_DIRECT_PROMPT)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _view_name(label: str) -> str:
    return next(name for name, view_label in photo_input.VIEW_LABELS if view_label == label)


def _describe(condition: str, photos, guide_path: Path, survey_text: str | None) -> dict:
    """모델 이름, 생성 설정, 입력 해시."""
    if condition in LABELED_PROMPTS:
        hashes = {template_inputs.input_name(label): _sha(Path(path).read_bytes()) for label, path in photos}
        hashes["guide"] = _sha(Path(guide_path).read_bytes())
        hashes["prompt"] = _sha(LABELED_PROMPTS[condition].encode("utf-8"))
        settings = GEMINI_SETTINGS
        if condition in CALL_CONFIGS:
            settings = {**settings, "max_output_tokens": CALL_CONFIGS[condition].max_output_tokens}
        return {"model": direct.MODEL, "settings": settings, "input_hashes": hashes}
    sent = photo_input.unfold_photos(photos)
    if condition == "upgraded":
        model = {"survey": color_pattern.SURVEY_MODEL, "unfold": color_pattern.UNFOLD_MODEL}
        settings, prompt = GEMINI_SETTINGS, PATTERN_UNFOLD_PROMPT
    elif condition in GOOGLE_DIRECT_PROMPTS:
        model, settings, prompt = direct.MODEL, GEMINI_SETTINGS, GOOGLE_DIRECT_PROMPTS[condition]
    else:
        model, settings = openai_images.MODEL, OPENAI_SETTINGS
        prompt = direct.prompt_for("openai", photos, BASE_DIRECT_PROMPT)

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


def copy_control(source_dir: Path, out_dir: Path, shoes=SHOES, runs: int = RUNS) -> list[Path]:
    """2026-11-30 direct_google 이미지를 out_dir/control/로 복사한다. 원본은 그대로 둔다.

    이미 있는 파일은 덮어쓰지 않는다. 새로 복사한 경로만 돌려준다.
    """
    copied = []
    for shoe in shoes:
        for n in range(1, runs + 1):
            source = Path(source_dir) / shoe / f"run_{n}.png"
            target = Path(out_dir) / CONTROL / shoe / f"run_{n}.png"
            if not source.exists() or target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            copied.append(target)
    return copied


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
    crops_root: Path = CROPS_ROOT,
    open_guide_path: Path = OPEN_GUIDE,
    condition_guides: dict[str, Path] | None = None,
) -> list[Path]:
    """저장된(또는 이미 있던) run_<n>.png 경로 목록을 돌려준다.

    재요청 뒤에도 이미지가 없던 회차(status "no_image")는 다시 돌려도 건너뛴다.
    rerun_empty=True일 때만 다시 요청한다. 실험 3 조건은 crops_root의 자른 사진과,
    open 조건이면 open_guide_path의 틀을 쓴다. 실험 4·5 조건은 condition_guides(기본 V2_GUIDES와
    TOE_LABEL_GUIDES)의 틀을 쓴다. 빈 이미지 응답은 EMPTY_RETRIES(기본 1회)만큼 다시 요청하고, 시도마다 종료 사유와
    응답 텍스트, 토큰 사용량, 소요 시간을 attempts에 남긴다.
    """
    condition_guides = {**V2_GUIDES, **TOE_LABEL_GUIDES} if condition_guides is None else condition_guides
    images.load(guide_path)   # 첫 유료 요청 전에 가이드 경로를 확인한다
    conditions = tuple(dict.fromkeys(conditions))   # 같은 조건을 두 번 돌리지 않는다

    def inputs_for(condition: str, shoe: str):
        """(보낼 사진 목록, 틀). 실험 3 조건만 자른 사진과 조건별 틀을 쓴다."""
        photos = photo_input.resolve(Path(photos_root) / shoe)
        if condition in SIDE_HEEL_TOP_PROMPTS:
            return template_inputs.side_heel_top_photos(photos), condition_guides[condition]
        if condition not in TEMPLATE_PROMPTS:
            return photos, guide_path
        with_top = condition.endswith("_top")
        frame = open_guide_path if condition.startswith("open_") else guide_path
        return template_inputs.template_photos(photos, Path(crops_root) / shoe, with_top), frame

    # 실험 3·4 입력(사진, 조건별 틀)이 빠져 있으면 첫 유료 요청 전에 멈춘다.
    for condition in conditions:
        if condition in LABELED_PROMPTS:
            for shoe in shoes:
                images.load(inputs_for(condition, shoe)[1])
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
            photos, frame = inputs_for(condition, shoe)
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
                described = _describe(condition, photos, frame, survey_text)
                start = time.monotonic()
                retries, usage, attempts = 0, {}, []
                try:
                    while True:
                        attempt_start = time.monotonic()
                        response = services.generate(condition, photos, frame, survey_text)
                        usage = _sum_usage(usage, response.usage) if attempts else response.usage
                        attempts.append({"finish_reason": response.finish_reason, "text": response.text,
                                         "images": len(response.images), "usage": response.usage,
                                         "seconds": round(time.monotonic() - attempt_start, 2)})
                        if response.images or retries >= EMPTY_RETRIES.get(condition, 1):
                            break
                        retries += 1
                except Exception as exc:
                    # 원문 메시지는 키나 요청 내용을 담을 수 있어 예외 종류만 남긴다.
                    # 앞선 빈 응답의 사용량과 재요청 횟수는 이미 쓴 비용이라 남긴다.
                    log({**identity, "status": "error", "error": type(exc).__name__, **described,
                         "usage": usage, "seconds": round(time.monotonic() - start, 2),
                         "empty_retries": retries, "attempts": attempts, "image": None})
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
                       "empty_retries": retries, "attempts": attempts,
                       "image": str(image_path) if response.images else None}
                if survey_usage is not None:
                    # 명세서를 만든 사용량은 한 번만 적는다 (나머지 회차는 재사용).
                    row["survey_usage"], survey_usage = survey_usage, None
                log(row)
                rows.append(row)
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="바로 생성 실험을 돌립니다 (유료 API 호출).")
    parser.add_argument("--experiment", choices=sorted(EXPERIMENTS), default="direct",
                        help="direct: 2026-11-30 실험, heel_toe: 2026-12-01 후속 실험, template_top: 실험 3, v2_template: 실험 4, toe_label: 실험 5")
    parser.add_argument("--conditions", nargs="+",
                        choices=CONDITIONS + HEEL_TOE_CONDITIONS + TEMPLATE_TOP_CONDITIONS + V2_CONDITIONS
                        + TOE_LABEL_CONDITIONS,
                        help="기본값은 실험의 조건 전부")
    parser.add_argument("--guide", default=str(EXPERIMENT_GUIDE))
    parser.add_argument("--rerun-empty", action="store_true",
                        help="재요청 뒤에도 이미지가 없던 회차를 다시 요청합니다")
    parser.add_argument("--copy-control", action="store_true",
                        help="2026-11-30 direct_google 이미지를 이 실험의 control/로 복사만 하고 끝냅니다")
    args = parser.parse_args(argv)
    out_dir, default_conditions, shoes, runs = EXPERIMENTS[args.experiment]
    if args.copy_control:
        copied = copy_control(OUT_DIR / "direct_google", out_dir)
        print(f"{len(copied)}장 복사 → {out_dir / CONTROL}")
        return 0
    setup_logging()
    try:
        paths = run_experiment(PHOTOS_ROOT, Path(args.guide), out_dir, RealServices(),
                               conditions=args.conditions or default_conditions,
                               shoes=shoes, runs=runs, rerun_empty=args.rerun_empty)
    except Exception as exc:  # noqa: BLE001 - 원문 메시지·트레이스백은 키를 담을 수 있다
        print(f"[run_experiment] 실패: {describe_error(exc)}", file=sys.stderr)
        return 1
    print(f"{len(paths)}장 → {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
