"""실험 4의 두 틀을 만든다 (R54, D12). 원본 파일은 덮어쓰지 않는다.

  mirror  guideline_2x3.png를 좌우 반전한 틀 → inputs/guides/guideline_2x3_mirror.png
          반전하면 글자가 뒤집히므로, 라벨 없는 틀을 반전한 뒤 라벨을 다시 적는다.
          오른쪽 = "바깥쪽 측면(lateral)", 왼쪽 = "안쪽 측면(medial)", "절개면"은 각 반쪽
          위쪽 긴 변의 가운데를 가리킨다.
  v2      inputs/guides/guideline_v2.jpg → inputs/guides/guideline_v2_2x3.png
          밝기 250 이상을 255로 올려 잔흔을 지우고, 흰 1468x2202 캔버스에 균등 축소해 놓는다.
          라벨은 같은 방식으로 적고, "절개면"은 위쪽 변의 왼쪽·오른쪽 구간 가운데를 가리킨다.

라벨의 글꼴·크기·지시선은 현재 틀(scripts/mark_guideline_margin.py)과 같다. v2 틀을 만드는 코드는
운영 스크립트 scripts/make_guideline_v2.py로 옮겼고 여기서는 그것을 부른다(결과는 같다). 비교 이미지는
outputs/experiments/v2_template/guide_compare.png 한 장이다(위: 현재 틀 | 반전 틀,
아래: v2 원본 | v2 틀).

    uv run python scripts/experiments/direct_color_pattern/make_v2_guides.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from scripts import mark_guideline_margin as current  # noqa: E402
# v2 틀 만드는 코드는 운영 스크립트로 옮겼다(R3). 반전 틀과 make_toe_guide.py는 같은 함수를 쓴다.
from scripts.make_guideline_v2 import (  # noqa: E402
    CANVAS, FACE_FRACTION, _changed, _dark, draw_cut_label, draw_side_labels, make_v2,
)
from scripts.make_guideline_v2 import DST as V2  # noqa: E402
from scripts.make_guideline_v2 import SOURCE as V2_SOURCE  # noqa: E402

CURRENT_2X3 = Path("inputs/guides/guideline_2x3.png")
MIRROR = Path("inputs/guides/guideline_2x3_mirror.png")
COMPARE = Path("outputs/experiments/v2_template/guide_compare.png")


def make_mirror(font) -> Image.Image:
    guide = Image.open(current.GUIDE).convert("RGB")
    frame = current.remove_ghosts(current.unlabelled(guide, Image.open(current.SOURCE).convert("RGB")))
    dy = (CANVAS[1] - guide.height) // 2
    clean = Image.new("RGB", CANVAS, (255, 255, 255))
    clean.paste(frame, (0, dy))
    mirror = ImageOps.mirror(clean)

    outline = _dark(ImageOps.mirror(frame)).getbbox()
    face_y = dy + outline[1] + round((outline[3] - outline[1]) * FACE_FRACTION)
    boxes = draw_side_labels(mirror, face_y, font)
    flipped = ImageOps.mirror(frame)
    for side in (-1, +1):
        x, y = current.top_long_edge_middle(flipped, side)
        boxes.append(draw_cut_label(mirror, x, y + dy, font))
        print(f"  반전 틀 절개면 → ({x}, {y + dy})")

    # 확인: 라벨 영역 밖에서 현재 틀을 반전한 것과 같아야 한다.
    reference = ImageOps.mirror(Image.open(CURRENT_2X3).convert("RGB"))
    old_labels = ImageChops.difference(reference, ImageOps.mirror(clean)).convert("L")
    old_mask = old_labels.point(lambda v: 255 if v > 8 else 0).filter(ImageFilter.MaxFilter(9))
    print(f"반전 틀: 라벨 영역 밖에서 현재 틀 반전본과 다른 픽셀 "
          f"{_changed(reference, mirror, boxes + _boxes(old_mask))}")
    return mirror


def _boxes(mask: Image.Image) -> list[tuple[int, int, int, int]]:
    """마스크를 큰 격자로 나눠 켜진 칸의 상자들. 라벨 영역을 넉넉히 덮는 데만 쓴다."""
    step, out = 40, []
    for y in range(0, mask.height, step):
        for x in range(0, mask.width, step):
            box = (x, y, min(x + step, mask.width) - 1, min(y + step, mask.height) - 1)
            if mask.crop((box[0], box[1], box[2] + 1, box[3] + 1)).getbbox():
                out.append(box)
    return out


def compare_sheet(pairs: list[tuple[Image.Image, Image.Image]]) -> Image.Image:
    gap = 40
    cells = [[ImageOps.contain(im, CANVAS, Image.LANCZOS) for im in pair] for pair in pairs]
    sheet = Image.new("RGB", (CANVAS[0] * 2 + gap, CANVAS[1] * len(pairs) + gap * (len(pairs) - 1)),
                      (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    for row, (a, b) in enumerate(cells):
        y = row * (CANVAS[1] + gap)
        sheet.paste(a, ((CANVAS[0] - a.width) // 2, y + (CANVAS[1] - a.height) // 2))
        sheet.paste(b, (CANVAS[0] + gap + (CANVAS[0] - b.width) // 2, y + (CANVAS[1] - b.height) // 2))
        draw.line([(CANVAS[0] + gap // 2, y), (CANVAS[0] + gap // 2, y + CANVAS[1])], fill=(255, 0, 0), width=2)
        if row:
            draw.line([(0, y - gap // 2), (sheet.width, y - gap // 2)], fill=(255, 0, 0), width=2)
    return sheet


def main() -> None:
    font = current.load_font(current.FONT_SIZE)
    mirror = make_mirror(font)
    v2, scale, margins = make_v2(font)
    MIRROR.parent.mkdir(parents=True, exist_ok=True)
    mirror.save(MIRROR)
    v2.save(V2)
    COMPARE.parent.mkdir(parents=True, exist_ok=True)
    compare_sheet([(Image.open(CURRENT_2X3).convert("RGB"), mirror),
                   (Image.open(V2_SOURCE).convert("RGB"), v2)]).save(COMPARE)
    print(f"{MIRROR}  {mirror.size}")
    print(f"{V2}  {v2.size}, 축소 배율 {scale:.4f}, 여백(왼쪽, 위, 오른쪽, 아래) {margins}")
    print(f"{COMPARE}")


if __name__ == "__main__":
    main()
