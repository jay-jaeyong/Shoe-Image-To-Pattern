"""실험 5의 라벨 틀을 만든다 (R63). 원본 틀은 덮어쓰지 않는다.

  inputs/guides/guideline_v2_2x3.png → inputs/guides/guideline_v2_2x3_toe.png
  아래쪽 여백에 "토캡 절개"를 적고, 위로 올라가는 지시선이 앞코 V자 틈의 꼭짓점을 가리킨다.
  글꼴·크기·지시선 색과 굵기는 "절개면" 라벨과 같다. 지시선은 V자 틈(패턴 밖)으로만 올라가고,
  꼭짓점 쪽 끝은 외곽선과 LEADER_GAP만큼 떨어진 자리에서 멈춘다.

비교 이미지는 outputs/experiments/toe_label/guide_compare.png 한 장이다(왼쪽: v2 틀, 오른쪽: 라벨 틀).

    uv run python scripts/experiments/direct_color_pattern/make_toe_guide.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from scripts import mark_guideline_margin as current  # noqa: E402
from scripts.experiments.direct_color_pattern import make_v2_guides  # noqa: E402

SOURCE = make_v2_guides.V2
TOE = Path("inputs/guides/guideline_v2_2x3_toe.png")
COMPARE = Path("outputs/experiments/toe_label/guide_compare.png")
TOE_TEXT = "토캡 절개"
APEX_SEARCH = 0.08   # 캔버스 가운데에서 좌우로 이 비율 안의 세로줄에서만 꼭짓점을 찾는다


def toe_apex(guide: Image.Image) -> tuple[int, int]:
    """앞코 V자 틈의 꼭짓점 (x, 그 세로줄에서 가장 아래 선 픽셀의 y).

    가운데 근처 세로줄마다 가장 아래의 어두운 픽셀을 보면, V자 틈 안에서는 그것이 틈의 두 변이고
    꼭짓점에서 가장 높다. 같은 높이가 여러 줄이면 그 가운데를 고른다.
    """
    px = guide.convert("L").load()
    half = round(guide.width * APEX_SEARCH)
    lowest = {}
    for x in range(guide.width // 2 - half, guide.width // 2 + half + 1):
        ys = [y for y in range(guide.height // 2, guide.height) if px[x, y] < current.DARK]
        if ys:
            lowest[x] = ys[-1]
    top = min(lowest.values())
    xs = [x for x, y in lowest.items() if y == top]
    return xs[len(xs) // 2], top


def add_toe_label(guide: Image.Image, font) -> tuple[Image.Image, dict]:
    """라벨을 그린 새 이미지와 {apex, text_center, leader: (x, 위 끝, 아래 끝), box}를 돌려준다."""
    canvas = guide.convert("RGB").copy()
    apex_x, apex_y = toe_apex(canvas)
    gray = canvas.convert("L")
    outline_bottom = gray.point(lambda v: 255 if v < current.DARK else 0).crop(
        (0, apex_y, canvas.width, canvas.height)).getbbox()[3] + apex_y
    text_y = (outline_bottom + canvas.height) // 2

    # 외곽선에서 LEADER_GAP 안쪽인 자리. 지시선 위 끝은 이 밖에서 멈춘다.
    near = gray.point(lambda v: 255 if v < current.DARK else 0).filter(
        ImageFilter.MaxFilter(2 * current.LEADER_GAP - 1)).load()
    top = next(y for y in range(apex_y + 1, canvas.height)
               if not any(near[x, y] for x in (apex_x - 1, apex_x, apex_x + 1)))
    bottom = text_y - current.FONT_SIZE // 2 - 8

    draw = ImageDraw.Draw(canvas)
    draw.text((apex_x, text_y), TOE_TEXT, fill=current.INK, font=font, anchor="mm")
    draw.line([(apex_x, top), (apex_x, bottom)], fill=current.LEADER, width=2)
    left, upper, right, lower = draw.textbbox((apex_x, text_y), TOE_TEXT, font=font, anchor="mm")
    box = (min(left, apex_x - 2) - 2, top - 2, max(right, apex_x + 2) + 2, lower + 2)
    return canvas, {"apex": (apex_x, apex_y), "text_center": (apex_x, text_y),
                    "leader": (apex_x, top, bottom), "box": box}


def main() -> None:
    guide = Image.open(SOURCE).convert("RGB")
    labelled, info = add_toe_label(guide, current.load_font(current.FONT_SIZE))
    changed = make_v2_guides._changed(guide, labelled, [info["box"]])
    if changed:
        raise SystemExit(f"라벨 영역 밖에서 {changed}픽셀이 바뀌었습니다.")
    TOE.parent.mkdir(parents=True, exist_ok=True)
    labelled.save(TOE)
    COMPARE.parent.mkdir(parents=True, exist_ok=True)
    make_v2_guides.compare_sheet([(guide, labelled)]).save(COMPARE)
    print(f"꼭짓점 {info['apex']}, 라벨 가운데 {info['text_center']}, "
          f"지시선 x {info['leader'][0]} y {info['leader'][1]}~{info['leader'][2]}, 바뀐 영역 상자 {info['box']}")
    print(f"라벨 영역 밖에서 {SOURCE}와 다른 픽셀 {changed}")
    print(f"{TOE}  {labelled.size}")
    print(f"{COMPARE}")


if __name__ == "__main__":
    main()
