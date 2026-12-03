#!/usr/bin/env python3
"""결과가 가이드라인 외곽선에 얼마나 맞는지 재는 도구 (넘침, 가로세로 비율, 채움).

실행 폴더마다 정리된 결과(color_pattern_direct/step_1_direct_unfold_generated_01.png)에서 패턴 마스크를 뽑아
운영 background_cleanup.template_silhouette이 만든 틀 실루엣(inputs/guides/guideline_v2_2x3.png)과 견준다.
캔버스는 424x632로 줄여서 잰다. 정의와 기준값은 조언자가 쓰던 임시 측정 스크립트와 같아서 숫자를 그대로 비교할 수 있다.

  - 패턴 마스크: 가장자리 배경 밝기(R·G·B 최솟값의 가장자리 띠 중앙값)보다 MARGIN 넘게 어두운 픽셀을 닫기와
    열기로 다듬고, 가장자리와 이어지지 않은 구멍을 메운 것.
  - overflow: 실루엣 밖에 있는 패턴 면적 / 실루엣 면적 (%). OVERFLOW_LIMIT(10%)를 넘으면 넘침으로 센다.
  - wr, hr: 패턴 bbox의 가로, 세로 길이 / 실루엣 bbox의 가로, 세로 길이. 1.0이면 외곽선과 같은 크기다.
  - fill: 실루엣 안에 있는 패턴 면적 / 실루엣 면적 (%).

실행 폴더 이름은 <신발>-<회차>이고, 신발별로 넘침 수를 센 뒤 전체 합계를 낸다.

    uv run python scripts/experiments/direct_color_pattern/measure_fit.py --runs outputs/prompt_compare/fit
    uv run python scripts/experiments/direct_color_pattern/measure_fit.py \\
        --runs outputs/label_compare/labeled outputs/defs_v2 --shoes asics_GEL-NYC defs-01
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from PIL import Image, ImageChops, ImageFilter, ImageStat  # noqa: E402

from services.color_pattern_direct import background_cleanup as bc  # noqa: E402

GUIDE = "inputs/guides/guideline_v2_2x3.png"
CLEANED = "color_pattern_direct/step_1_direct_unfold_generated_01.png"
SIZE = (424, 632)
MARGIN = 14              # 배경 밝기보다 이만큼 넘게 어두우면 패턴 픽셀
OVERFLOW_LIMIT = 10.0    # overflow(%)가 이를 넘으면 넘침


@dataclass(frozen=True)
class Fit:
    overflow: float
    wr: float
    hr: float
    fill: float

    @property
    def overflowed(self) -> bool:
        return self.overflow > OVERFLOW_LIMIT


def _area(mask: Image.Image) -> float:
    return ImageStat.Stat(mask).sum[0] / 255


def pattern_mask(image: Image.Image, size: tuple[int, int] = SIZE) -> Image.Image:
    """패턴 본체 마스크 (255가 패턴). 배경과 같은 흰 원단 안쪽 구멍은 메운다."""
    flat = bc._flatten(image).resize(size, Image.BOX)
    r, g, b = flat.split()
    darkest = ImageChops.darker(ImageChops.darker(r, g), b)
    background = bc._border_median(darkest)
    mask = darkest.point(lambda v: 255 if v < background - MARGIN else 0)
    mask = mask.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5))
    mask = mask.filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(5))
    return ImageChops.invert(bc._border_connected(ImageChops.invert(mask)))


def measure(image: Image.Image, silhouette: Image.Image) -> Fit | None:
    """패턴이 없으면 None."""
    mask = pattern_mask(image, silhouette.size)
    box, sil_box = mask.getbbox(), silhouette.getbbox()
    if box is None:
        return None
    sil_area = _area(silhouette)
    return Fit(
        overflow=round(_area(ImageChops.subtract(mask, silhouette)) / sil_area * 100, 1),
        wr=round((box[2] - box[0]) / (sil_box[2] - sil_box[0]), 3),
        hr=round((box[3] - box[1]) / (sil_box[3] - sil_box[1]), 3),
        fill=round(_area(ImageChops.multiply(mask, silhouette)) / sil_area * 100, 1))


def measure_runs(roots: list[Path], silhouette: Image.Image,
                 shoes: list[str] | None = None) -> list[tuple[str, str, Fit]]:
    """(신발, 실행 이름, 측정값) 목록. 결과 이미지가 없거나 패턴이 없는 실행은 건너뛴다."""
    rows = []
    for root in roots:
        for run in sorted(p for p in root.iterdir() if p.is_dir()):
            shoe = run.name.rsplit("-", 1)[0]
            path = run / CLEANED
            if (shoes and shoe not in shoes) or not path.exists():
                continue
            fit = measure(Image.open(path), silhouette)
            if fit:
                rows.append((shoe, f"{root.name}/{run.name}", fit))
    return rows


def report(rows: list[tuple[str, str, Fit]]) -> str:
    lines = [f"{'run':50s} {'overflow%':>9s} {'wr':>6s} {'hr':>6s} {'fill%':>6s}"]
    counts: dict[str, list[int]] = {}
    for shoe, name, fit in rows:
        flag = "  OVER" if fit.overflowed else ""
        lines.append(f"{name:50s} {fit.overflow:9.1f} {fit.wr:6.3f} {fit.hr:6.3f} {fit.fill:6.1f}{flag}")
        counts.setdefault(shoe, []).append(fit.overflowed)
    lines.append("")
    lines += [f"{shoe:32s} overflow {sum(c)}/{len(c)}" for shoe, c in counts.items()]
    lines.append(f"{'total':32s} overflow {sum(sum(c) for c in counts.values())}/{len(rows)}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", nargs="+", required=True, type=Path, help="실행 폴더들이 든 루트 (여러 개 가능)")
    parser.add_argument("--shoes", nargs="+", help="이 신발들만 잰다 (실행 폴더 이름에서 -회차를 뺀 이름)")
    parser.add_argument("--guide", default=GUIDE, type=Path)
    args = parser.parse_args(argv)
    silhouette = bc.template_silhouette(Image.open(args.guide), SIZE)
    print(report(measure_runs(args.runs, silhouette, args.shoes)))


if __name__ == "__main__":
    main()
