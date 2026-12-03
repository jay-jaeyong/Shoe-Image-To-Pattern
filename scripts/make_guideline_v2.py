#!/usr/bin/env python3
"""기본 가이드라인(v2 틀)을 만듭니다.

inputs/guides/guideline_v2.jpg → inputs/guides/guideline_v2_2x3.png (1468x2202, 2:3)

밝기 250 이상을 255로 올려 잔흔을 지우고, 그림 영역을 잘라 흰 1468x2202 캔버스에 균등
축소해 가운데 놓습니다(좌우 여백 215). 라벨은 틀이 왼쪽 신발 기준이므로 왼쪽에
"안쪽 측면(medial)", 오른쪽에 "바깥쪽 측면(lateral)"을 세로로 적고, "절개면" 두 개는 위쪽
변의 왼쪽·오른쪽 구간 가운데를 가리킵니다. 글꼴·크기·지시선은 예전 틀
(scripts/mark_guideline_margin.py)과 같습니다.

끝에 라벨 영역 밖에서 균등 축소본과 다른 픽셀 수(0이어야 함)와, 저장 전 파일이 있으면 그
파일과 다른 픽셀 수를 출력합니다. 틀 이미지는 Git에 넣지 않습니다.

--source는 손대지 않은 원본 guideline_v2.jpg여야 합니다. 다시 저장하거나 고친 파일을 주면 결과
픽셀이 달라집니다. --out은 PNG여야 하고 원본과 같은 파일(하드 링크 포함)이면 거부합니다.

    uv run python scripts/make_guideline_v2.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import mark_guideline_margin as current  # noqa: E402

SOURCE = Path("inputs/guides/guideline_v2.jpg")
DST = Path("inputs/guides/guideline_v2_2x3.png")

CANVAS = current.CANVAS                 # (1468, 2202)
# 실험에 쓴 틀과 같은 픽셀은 이 글꼴로만 나온다. 다른 글꼴로 바꿔 만들지 않는다.
REQUIRED_FONT = "/System/Library/Fonts/AppleSDGothicNeo.ttc"
LATERAL_TEXT = "바깥쪽 측면(lateral)"
MEDIAL_TEXT = "안쪽 측면(medial)"

# 예전 틀의 좌우 라벨 자리 (guideline.png에서 잰 값)
TEXT_INSET = 88          # 세로 글자 가운데와 캔버스 가장자리 사이
LEADER_START = 122       # 지시선이 시작하는 자리 (캔버스 가장자리에서)
SIDE_GAP = 10            # 지시선 끝과 외곽선 사이
FACE_FRACTION = 0.797    # 외곽 높이 중 좌우 라벨 지시선의 높이 (위에서부터)

# v2 원본의 위쪽 변은 세 구간이다. 가운데 구간은 선의 결이 달라 이음매가 보인다(원본 좌표에서 잼).
V2_TOP_JOINS = (1358, 1918)
V2_SIDE_MARGIN = 215     # 좌우 라벨 자리. 예전 틀의 외곽 좌우 여백(약 210~257)에 맞춘다.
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
    if not cols:
        raise ValueError(f"라벨을 놓을 y={y} 행에서 틀의 외곽선을 찾지 못했습니다. 원본 틀을 확인하세요.")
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
    """예전 틀과 같이: 위 여백에 '절개면', 아래로 지시선, 외곽선 앞에서 멈춤."""
    draw = ImageDraw.Draw(canvas)
    text_y = edge_y - current.LABEL_RISE
    draw.text((x, text_y), current.CUT_TEXT, fill=current.INK, font=font, anchor="mm")
    bottom = edge_y - current.LEADER_GAP
    draw.line([(x, text_y + current.FONT_SIZE // 2 + 8), (x, bottom)], fill=current.LEADER, width=2)
    return (x - 60, text_y - 30, x + 60, bottom + 2)


def _top_y(canvas: Image.Image, x: int) -> int:
    px = canvas.convert("L").load()
    y = next((y for y in range(canvas.height) if px[x, y] < current.DARK), None)
    if y is None:
        raise ValueError(f"'절개면'을 놓을 x={x} 열에서 틀의 위쪽 변을 찾지 못했습니다. 원본 틀을 확인하세요.")
    return y


def _changed(a: Image.Image, b: Image.Image, skip: list[tuple]) -> int:
    """skip 상자 밖에서 어느 채널이든 1이라도 다른 픽셀 수."""
    dr, dg, db = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).split()
    diff = ImageChops.lighter(dr, ImageChops.lighter(dg, db)).point(lambda v: 255 if v else 0)
    mask = Image.new("L", a.size, 255)
    for box in skip:
        ImageDraw.Draw(mask).rectangle(box, fill=0)
    return sum(ImageChops.multiply(diff, mask).histogram()[1:])


def make_v2(font, source_path: Path = SOURCE) -> tuple[Image.Image, float, tuple[int, int, int, int]]:
    """(틀, 축소 배율, 여백(왼쪽, 위, 오른쪽, 아래))."""
    source = Image.open(source_path).convert("RGB")
    whiten = source.convert("L").point(lambda v: 255 if v >= WHITE_FROM else 0)
    cleaned = Image.composite(Image.new("RGB", source.size, (255, 255, 255)), source, whiten)
    bbox = _dark(cleaned).getbbox()
    if bbox is None:
        raise ValueError(f"원본 틀에서 외곽선(밝기 {current.DARK} 미만인 선)을 찾지 못했습니다: {source_path}")
    drawing = cleaned.crop(bbox)

    scale = (CANVAS[0] - 2 * V2_SIDE_MARGIN) / drawing.width
    size = (round(drawing.width * scale), round(drawing.height * scale))
    scaled = drawing.resize(size, Image.LANCZOS)
    left, top = (CANVAS[0] - size[0]) // 2, (CANVAS[1] - size[1]) // 2
    need = current.LABEL_RISE + current.FONT_SIZE   # 위 여백에 '절개면' 글자가 잘리지 않고 들어갈 자리
    if top < need:
        raise ValueError(f"틀이 너무 길어 위 여백({top}px)에 '절개면' 라벨이 들어가지 않습니다 "
                         f"(필요 {need}px). 원본 틀을 확인하세요.")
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="기본 가이드라인(v2 틀)을 만듭니다.")
    parser.add_argument("--source", default=str(SOURCE), help="손대지 않은 원본 틀 (guideline_v2.jpg)")
    parser.add_argument("--out", default=str(DST))
    args = parser.parse_args(argv)
    out = Path(args.out)
    if out.suffix.lower() != ".png":
        parser.error(f"--out은 PNG 파일이어야 합니다: {out}")
    source = Path(args.source)
    if out.resolve() == source.resolve() or (out.exists() and source.exists() and out.samefile(source)):
        parser.error(f"--out이 원본과 같은 파일입니다: {out}")

    try:
        font = ImageFont.truetype(REQUIRED_FONT, current.FONT_SIZE)
    except OSError:
        parser.error(f"라벨 글꼴 {REQUIRED_FONT}을 열 수 없습니다. 같은 픽셀의 틀은 macOS의 AppleSDGothicNeo로만 "
                     f"만들어집니다. 다른 시스템에서는 승인된 guideline_v2_2x3.png를 inputs/guides/에 복사하세요.")
    v2, scale, margins = make_v2(font, Path(args.source))
    if out.exists():
        before = Image.open(out).convert("RGB")
        same_size = before.size == v2.size
        print(f"기존 파일과의 픽셀 차이 {_changed(before, v2, []) if same_size else '(크기 다름)'}")
    out.parent.mkdir(parents=True, exist_ok=True)
    v2.save(out)
    print(f"{out}  {v2.size}, 축소 배율 {scale:.4f}, 여백(왼쪽, 위, 오른쪽, 아래) {margins}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
