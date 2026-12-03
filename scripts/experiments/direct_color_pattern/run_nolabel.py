"""라벨 없는 틀 비교 실행기 (유료).

inputs/photos의 신발 폴더마다(이름순) 2회씩, 운영 바로 생성과 같은 입력 조립(photo_input의 네 장
조립: 사진 라벨, GUIDE_LABEL, 틀, 프롬프트)과 같은 모델·호출 설정(RUN_CONFIG, 출력 토큰 한도도 운영과 같음)·빈 응답
재요청(새 세션, 최대 2회)으로 보낸다. 다른 것은 두 가지다: 틀은 라벨·지시선을 지운
inputs/guides/guideline_v2_2x3_nolabel.png, 프롬프트는 NOLABEL_PROMPT. 배경 정리는 하지 않는다.

결과: outputs/label_compare/nolabel/<신발>-<회차>/raw.png
기록: outputs/label_compare/nolabel/runs.jsonl (회차마다 한 줄: 신발, 회차, 상태, 시도별 종료 사유·사용량·
소요 시간, 입력 해시). 이미 있는 raw.png는 건너뛰므로 멈춰도 다시 돌리면 이어서 한다.

    uv run python scripts/experiments/direct_color_pattern/run_nolabel.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from scripts._common import SAFE_ERRORS, describe_error, setup_logging  # noqa: E402
from scripts.experiments.direct_color_pattern.prompt_variants import NOLABEL_PROMPT  # noqa: E402
from services.color_pattern import photo_input  # noqa: E402
from services.color_pattern_direct import service as direct  # noqa: E402
from services.utils import images  # noqa: E402

PHOTOS_ROOT = Path("inputs/photos")
GUIDE = Path("inputs/guides/guideline_v2_2x3_nolabel.png")
OUT_DIR = Path("outputs/label_compare/nolabel")
RUNS = 2


def _sha(path_or_text) -> str:
    data = path_or_text.encode("utf-8") if isinstance(path_or_text, str) else Path(path_or_text).read_bytes()
    return hashlib.sha256(data).hexdigest()


def run_nolabel(photos_root: Path = PHOTOS_ROOT, guide: Path = GUIDE, out_dir: Path = OUT_DIR,
                shoes: list[str] | None = None, runs: int = RUNS) -> list[Path]:
    """저장된(또는 이미 있던) raw.png 경로 목록. 입력이 빠진 신발이 있으면 첫 유료 요청 전에 멈춘다."""
    photos_root, out_dir = Path(photos_root), Path(out_dir)
    shoes = sorted(shoes if shoes is not None else (p.name for p in photos_root.iterdir() if p.is_dir()))
    images.load(guide)
    # 신발마다 운영과 같은 방식으로 조립한다. 사진이 빠지면 여기서 MissingViewsError가 난다.
    inputs = {}
    for shoe in shoes:
        views = photo_input.find_views(photos_root / shoe)
        parts = photo_input.build_four_view_parts(views, guide, NOLABEL_PROMPT)
        names = dict((label, name) for name, label in photo_input.VIEW_LABELS)
        hashes = {names[label]: _sha(path) for label, path in views if names[label] in photo_input.FOUR_VIEWS}
        inputs[shoe] = (parts, {**hashes, "guide": _sha(guide), "prompt": _sha(NOLABEL_PROMPT)})

    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for shoe in shoes:
        parts, hashes = inputs[shoe]
        for n in range(1, runs + 1):
            path = out_dir / f"{shoe}-{n}" / "raw.png"
            if path.exists():
                paths.append(path)
                continue
            attempts = direct.request_image(parts)
            response = attempts[-1][0]
            if response.images:
                path.parent.mkdir(parents=True, exist_ok=True)
                response.images[0].save(path)
                paths.append(path)
            row = {"shoe": shoe, "run": n, "status": "ok" if response.images else "no_image",
                   "model": direct.MODEL, "max_output_tokens": direct.MAX_OUTPUT_TOKENS,
                   "attempts": [{"finish_reason": r.finish_reason, "images": len(r.images), "usage": r.usage,
                                 "seconds": seconds} for r, seconds in attempts],
                   "input_hashes": hashes, "image": str(path) if response.images else None}
            with (out_dir / "runs.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return paths


def main() -> int:
    setup_logging()
    try:
        paths = run_nolabel()
    except SAFE_ERRORS as exc:   # 로컬 입력 문제·정해진 안내는 그대로 보여 준다
        print(f"[run_nolabel] 실패: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - 원문 메시지·트레이스백은 키를 담을 수 있다
        print(f"[run_nolabel] 실패: {describe_error(exc)}", file=sys.stderr)
        return 1
    print(f"{len(paths)}장 → {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
