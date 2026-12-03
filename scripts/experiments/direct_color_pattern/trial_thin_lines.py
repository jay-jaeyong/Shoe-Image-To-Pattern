#!/usr/bin/env python3
"""시험: 본체에 붙은 라벨 지시선 지우기를 이미 정리된 결과 위에 적용해 본다.

이 규칙은 이제 운영 배경 정리(clean_background)가 쓴다(background_cleanup.erase_thin_lines). 이 스크립트는
저장된 정리 결과(..._generated_01.png)에 그 함수만 다시 적용해 바뀌는 곳을 눈으로 확인하는 용도다.
규칙은 다음과 같다.

  틀 실루엣 밖에서, 배경보다 THIN_LINE_MARGIN 넘게 어둡고 무채색이며
  가는(어두운 픽셀 마스크에 THIN_KERNEL x THIN_KERNEL 열기를 해도 살아남지 못하는) 픽셀의 덩어리 가운데 다음을
  모두 만족하는 것을 주변 배경색으로 지운다.
    - 길이(bbox 긴 변)가 THIN_MIN_LENGTH 이상이고 곧다 (짧은 변 <= 긴 변 x THIN_STRAIGHT + 3).
    - 픽셀의 절반 이상이 실루엣에서 THIN_FAR 넘게 떨어져 있다 (외곽선 바로 옆 자국은 제외).
    - 둘레 THIN_NEIGHBOR 띠에서 흰색이 아닌 픽셀이 THIN_MAX_NEIGHBOR_FRACTION 이하다 (허공에 놓인 선만. 본체
      가장자리를 따라가는 어두운 자국은 한쪽이 원단이라 비율이 높다).

실루엣 밖으로 삐져나온 두꺼운 원단은 열기에서 살아남으므로 건드리지 않는다. 기본 입력은
outputs/prompt_compare/new, outputs/label_compare/labeled, outputs/defs_v2의 모든 실행이고, 결과는
outputs/cleanup_trial/<묶음>/<실행>.png와 index.html에 쓴다. 바뀐 실행만 목록에 넣는다.

    uv run python scripts/experiments/direct_color_pattern/trial_thin_lines.py
"""

from __future__ import annotations

import argparse
import html
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from scripts.experiments.direct_color_pattern.make_judging import _ZOOM_SCRIPT  # noqa: E402
from scripts.make_gallery import _OVERLAY, _STYLE, _figure  # noqa: E402
from services.color_pattern_direct.background_cleanup import (  # noqa: E402
    THIN_KERNEL as KERNEL, THIN_LINE_MARGIN as LINE_MARGIN, THIN_MIN_LENGTH as MIN_LENGTH,
    _changed_mask, _components, erase_thin_lines,
)

GUIDE = "inputs/guides/guideline_v2_2x3.png"
RAW = "color_pattern_direct/step_1_direct_unfold_raw_01.png"
CLEANED = "color_pattern_direct/step_1_direct_unfold_generated_01.png"
GROUPS = (("new", "outputs/prompt_compare/new"),
          ("labeled", "outputs/label_compare/labeled"),
          ("defs_v2", "outputs/defs_v2"))
OUT = Path("outputs/cleanup_trial")


def _changed_boxes(before: Image.Image, after: Image.Image, join: int = 25) -> list[tuple[int, int, int, int]]:
    """바뀐 픽셀의 덩어리별 bbox (join픽셀 안은 한 덩어리로 묶는다)."""
    mask = _changed_mask(after, before).filter(ImageFilter.MaxFilter(2 * join + 1))
    return [(min(a for _, a, _ in runs), min(y for y, _, _ in runs),
             max(z for _, _, z in runs), max(y for y, _, _ in runs) + 1) for runs in _components(mask)]


def _marked(image: Image.Image, boxes, pad: int = 12) -> Image.Image:
    out = image.convert("RGB")
    draw = ImageDraw.Draw(out)
    for x0, y0, x1, y1 in boxes:
        draw.rectangle((x0 - pad, y0 - pad, x1 + pad, y1 + pad), outline=(255, 0, 0), width=5)
    return out


def _runs(group_root: Path) -> list[str]:
    if not group_root.is_dir():
        return []
    return sorted(p.name for p in group_root.iterdir() if (p / CLEANED).is_file() and (p / RAW).is_file())


_PAGE_STYLE = ".run figure img { width: 300px; } .run { margin-bottom: 8px; }"


def run_trial(guide_path: str, out: Path, **params) -> list[dict]:
    guide = Image.open(guide_path)
    rows = []
    for group, root in GROUPS:
        for run in _runs(Path(root)):
            current = Image.open(Path(root) / run / CLEANED)
            trial, _ = erase_thin_lines(current, guide, **params)
            diff = _changed_mask(trial, current.convert("RGB"))
            count = diff.histogram()[255]
            if not count:
                continue
            boxes = _changed_boxes(current.convert("RGB"), trial)
            (out / group).mkdir(parents=True, exist_ok=True)
            trial.save(out / group / f"{run}.png")
            _marked(current, boxes).save(out / group / f"{run}_marked.png")
            rows.append({"group": group, "run": run, "root": root, "pixels": count, "boxes": boxes})
    return rows


def write_index(rows: list[dict], out: Path, total: int, params: dict) -> Path:
    sections = []
    for row in rows:
        group, run, root = row["group"], row["run"], row["root"]
        rel_root = Path(os.path.relpath(root, out)).as_posix()
        caption = f"{run} ({group})"
        sections.append(
            f"<h3>{html.escape(caption)} — 바뀐 픽셀 {row['pixels']:,}개, 영역 {len(row['boxes'])}곳</h3>"
            '<div class="run">'
            + _figure(f"{rel_root}/{run}/{RAW}", "정리 전 원본")
            + _figure(f"{rel_root}/{run}/{CLEANED}", "현재 정리 결과")
            + _figure(f"{group}/{run}.png", "시험 정리 결과")
            + _figure(f"{group}/{run}_marked.png", "시험으로 바뀐 곳(빨간 상자)")
            + "</div>"
        )
    page = (
        '<!doctype html>\n<html lang="ko"><head><meta charset="utf-8"><title>얇은 선 지우기 시험</title>\n'
        f"<style>{_STYLE}{_PAGE_STYLE}</style></head><body>\n<h1>얇은 선 지우기 시험</h1>\n"
        f"<p>전체 {total}개 실행 중 시험이 픽셀을 바꾼 {len(rows)}개만 보입니다. 변수: "
        f"{html.escape(', '.join(f'{k}={v}' for k, v in params.items()))}. "
        "이미지를 누르면 크게 볼 수 있습니다 (휠·+/- 확대 축소, 끌어서 이동, Esc로 닫기).</p>\n"
        + "".join(sections) + _OVERLAY + f"<script>{_ZOOM_SCRIPT}</script>\n</body></html>\n"
    )
    path = out / "index.html"
    path.write_text(page, encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="본체에 붙은 라벨 지시선 지우기 시험 (운영 코드는 바꾸지 않음).")
    parser.add_argument("--guide", default=GUIDE)
    parser.add_argument("--out", default=str(OUT))
    parser.add_argument("--kernel", type=int, default=KERNEL)
    parser.add_argument("--line-margin", type=int, default=LINE_MARGIN)
    parser.add_argument("--min-length", type=int, default=MIN_LENGTH)
    args = parser.parse_args(argv)
    if not Path(args.guide).is_file():
        parser.error(f"틀 이미지가 없습니다: {args.guide}")
    params = {"kernel": args.kernel, "line_margin": args.line_margin,
              "min_length": args.min_length}
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    total = sum(len(_runs(Path(root))) for _, root in GROUPS)
    rows = run_trial(args.guide, out, **params)
    print(write_index(rows, out, total, params))
    print(f"바뀐 실행 {len(rows)}개 / 전체 {total}개")
    for row in rows:
        print(f"{row['group']}/{row['run']}: 픽셀 {row['pixels']:,}개, bbox {row['boxes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
