"""실험 4의 두 틀을 만든다 (R54, D12). 원본 파일은 덮어쓰지 않는다.

  mirror  guideline_2x3.png를 좌우 반전한 틀 → inputs/guides/guideline_2x3_mirror.png
          반전하면 글자가 뒤집히므로, 라벨 없는 틀을 반전한 뒤 라벨을 다시 적는다.
          오른쪽 = "바깥쪽 측면(lateral)", 왼쪽 = "안쪽 측면(medial)", "절개면"은 각 반쪽
          위쪽 긴 변의 가운데를 가리킨다.
  v2      inputs/guides/guideline_v2.jpg → inputs/guides/guideline_v2_2x3.png
          밝기 250 이상을 255로 올려 잔흔을 지우고, 흰 1468x2202 캔버스에 균등 축소해 놓는다.
          라벨은 같은 방식으로 적고, "절개면"은 위쪽 변의 왼쪽·오른쪽 구간 가운데를 가리킨다.

라벨의 글꼴·크기·지시선은 현재 틀(scripts/mark_guideline_margin.py)과 같다. 비교 이미지는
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

CURRENT_2X3 = Path("inputs/guides/guideline_2x3.png")
MIRROR = Path("inputs/guides/guideline_2x3_mirror.png")
V2_SOURCE = Path("inputs/guides/guideline_v2.jpg")
V2 = Path("inputs/guides/guideline_v2_2x3.png")
COMPARE = Path("outputs/experiments/v2_template/guide_compare.png")

CANVAS = current.CANVAS                 # (1468, 2202)
LATERAL_TEXT = "바깥쪽 측면(lateral)"
MEDIAL_TEXT = "안쪽 측면(medial)"

# 현재 틀의 좌우 라벨 자리 (guideline.png에서 잰 값)
TEXT_INSET = 88          # 세로 글자 가운데와 캔버스 가장자리 사이
LEADER_START = 122       # 지시선이 시작하는 자리 (캔버스 가장자리에서)
SIDE_GAP = 10            # 지시선 끝과 외곽선 사이
FACE_FRACTION = 0.797    # 외곽 높이 중 좌우 라벨 지시선의 높이 (위에서부터)

# v2 원본의 위쪽 변은 세 구간이다. 가운데 구간은 선의 결이 달라 이음매가 보인다(원본 좌표에서 잼).
V2_TOP_JOINS = (1358, 1918)
V2_SIDE_MARGIN = 215     # 좌우 라벨 자리. 현재 틀의 외곽 좌우 여백(약 210~257)에 맞춘다.
WHITE_FROM = 250         # 이 밝기 이상은 잔흔으로 보고 흰색으로


def _dark(image: Image.Image) -> Image.Image:
    return image.convert("L").point(lambda v: 255 if v < current.DARK else 0)


def _paste_rotated(canvas: Image.Image, text: str, font, center: tuple[int, int], angle: int) -> None:
    left, top, right, bottom = font.getbbox(text)
    strip = Image.new("RGBA", (right - left + 8, bottom - top + 8), (0, 0, 0, 0))
    ImageDraw.Draw(strip).text((4 - left, 4 - top), text, fill=current.INK + (255,), font=font)
    strip = strip.rotate(angle, expand=True, resample=Image.BICUBIC)
    canvas.paste(strip, (center[0] - strip.width // 2, center[1] - strip.height // 2), strip)


def _outline_x(canvas: Image.Image, y: int) -> tuple[int, int]:
    """y행에서 가장 바깥 외곽선의 왼쪽·오른쪽 x (라벨 여백 안쪽만 본다)."""
    px = canvas.convert("L").load()
    cols = [x for x in range(LEADER_START + 40, canvas.width - LEADER_START - 40) if px[x, y] < current.DARK]
    return cols[0], cols[-1]


def draw_side_labels(canvas: Image.Image, y: int, font) -> list[tuple[int, int, int, int]]:
    """왼쪽 = medial(90도), 오른쪽 = lateral(-90도). 그린 영역 상자를 돌려준다."""
    left_x, right_x = _outline_x(canvas, y)
    width = canvas.width
    _paste_rotated(canvas, MEDIAL_TEXT, font, (TEXT_INSET, y), 90)
    _paste_rotated(canvas, LATERAL_TEXT, font, (width - TEXT_INSET, y), -90)
    draw = ImageDraw.Draw(canvas)
    draw.line([(LEADER_START, y), (left_x - SIDE_GAP, y)], fill=current.LEADER, width=2)
    draw.line([(width - LEADER_START, y), (right_x + SIDE_GAP, y)], fill=current.LEADER, width=2)
    return [(0, y - 140, left_x - SIDE_GAP + 2, y + 140), (right_x + SIDE_GAP - 2, y - 140, width, y + 140)]


def draw_cut_label(canvas: Image.Image, x: int, edge_y: int, font) -> tuple[int, int, int, int]:
    """현재 틀과 같이: 위 여백에 '절개면', 아래로 지시선, 외곽선 앞에서 멈춤."""
    draw = ImageDraw.Draw(canvas)
    text_y = edge_y - current.LABEL_RISE
    draw.text((x, text_y), current.CUT_TEXT, fill=current.INK, font=font, anchor="mm")
    bottom = edge_y - current.LEADER_GAP
    draw.line([(x, text_y + current.FONT_SIZE // 2 + 8), (x, bottom)], fill=current.LEADER, width=2)
    return (x - 60, text_y - 30, x + 60, bottom + 2)


def _top_y(canvas: Image.Image, x: int) -> int:
    px = canvas.convert("L").load()
    return next(y for y in range(canvas.height) if px[x, y] < current.DARK)


def _changed(a: Image.Image, b: Image.Image, skip: list[tuple]) -> int:
    diff = ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v else 0)
    mask = Image.new("L", a.size, 255)
    for box in skip:
        ImageDraw.Draw(mask).rectangle(box, fill=0)
    return sum(ImageChops.multiply(diff, mask).histogram()[1:])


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


def make_v2(font) -> tuple[Image.Image, float, tuple[int, int, int, int]]:
    source = Image.open(V2_SOURCE).convert("RGB")
    whiten = source.convert("L").point(lambda v: 255 if v >= WHITE_FROM else 0)
    cleaned = Image.composite(Image.new("RGB", source.size, (255, 255, 255)), source, whiten)
    bbox = _dark(cleaned).getbbox()
    drawing = cleaned.crop(bbox)

    scale = (CANVAS[0] - 2 * V2_SIDE_MARGIN) / drawing.width
    size = (round(drawing.width * scale), round(drawing.height * scale))
    scaled = drawing.resize(size, Image.LANCZOS)
    left, top = (CANVAS[0] - size[0]) // 2, (CANVAS[1] - size[1]) // 2
    canvas = Image.new("RGB", CANVAS, (255, 255, 255))
    canvas.paste(scaled, (left, top))
    plain = canvas.copy()
    margins = (left, top, CANVAS[0] - left - size[0], CANVAS[1] - top - size[1])

    face_y = top + round(size[1] * FACE_FRACTION)
    boxes = draw_side_labels(canvas, face_y, font)
    outer_left, outer_right = bbox[0], bbox[2] - 1
    for start, end in ((outer_left, V2_TOP_JOINS[0]), (V2_TOP_JOINS[1], outer_right)):
        x = left + round(((start + end) / 2 - bbox[0]) * scale)
        y = _top_y(canvas, x)
        boxes.append(draw_cut_label(canvas, x, y, font))
        print(f"  v2 틀 절개면 → ({x}, {y}) (원본 구간 x {start}~{end})")

    # 확인: 라벨 밖에서는 균등 축소한 그림 그대로여야 한다.
    print(f"v2 틀: 라벨 영역 밖에서 균등 축소본과 다른 픽셀 {_changed(plain, canvas, boxes)}")
    outline = _dark(plain).getbbox()
    print(f"v2 틀: 외곽 가로/세로 비 원본 {drawing.width / drawing.height:.4f}, "
          f"틀 {(outline[2] - outline[0]) / (outline[3] - outline[1]):.4f}")
    return canvas, scale, margins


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
