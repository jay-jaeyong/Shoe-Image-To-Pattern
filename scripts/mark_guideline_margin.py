#!/usr/bin/env python3
"""2:3 가이드라인을 만듭니다.

inputs/guides/guideline.png (1468x1550) → inputs/guides/guideline_2x3.png (1468x2202)

출력 이미지(2K, 2:3)와 같은 비율의 틀을 주려고 캔버스만 세로로 늘립니다.
틀의 축척은 그대로 두고 세로 가운데에 놓습니다. guideline.png는 덮어쓰지 않습니다.

guideline.png는 라벨 없는 원본(guides/회전_5도_선수정_v3.png, 1381x1538)을
(43, 4)에 놓고 라벨을 얹은 것입니다. 이 스크립트의 예전 판본은 그 원본에서
guideline.png를 재현하지 못합니다(절개면 행을 찾지 못하고 멈춤). 그래서 새로
그리지 않고, guideline.png에서 바뀌어야 할 것만 고칩니다.

  - 옛 "절개면" 글자와 지시선(위쪽 안쪽의 짧은 변을 가리킴)은 원본 픽셀로
    되돌려 지웁니다. 하얗게 칠하지 않으므로 지시선이 스치던 굵은 안쪽 곡선이
    그대로 남습니다.
  - "절개면" 글자는 위쪽 여백에 다시 적고, 지시선은 각 반쪽의 위쪽 긴 변
    (바깥 모서리에서 가운데 구멍까지의 위쪽 외곽선) 가운데를 외곽선에 닿기
    전까지 가리킵니다.
  - 오른쪽 여백과 medial 면 안쪽의 옅은 회색 잔상을 지웁니다. 어두운 선에서
    2px 안쪽은 건드리지 않으므로 외곽선과 그 안티앨리어싱은 남습니다.
  - "바깥쪽 측면(lateral)", "안쪽 측면(medial)" 라벨은 틀 기준 같은 자리에 둡니다.

끝에 잔상 영역·글자 영역 밖에서 바뀐 어두운 픽셀 수를 출력합니다. 0이어야 합니다.

    uv run python scripts/mark_guideline_margin.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

GUIDE = Path("inputs/guides/guideline.png")
SOURCE = Path("guides/회전_5도_선수정_v3.png")
DST = Path("inputs/guides/guideline_2x3.png")
COMPARE = Path("outputs/experiments/2026-11-30_direct/guide_compare.png")

SOURCE_OFFSET = (43, 4)        # guideline.png 안에서 SOURCE가 놓인 자리
CANVAS = (1468, 2202)          # 2:3

FONT_CANDIDATES = (
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
)

INK = (0, 0, 0)
LEADER = (150, 150, 150)       # 지시선. 패턴 재단선과 구별되도록 옅은 회색
FONT_SIZE = 30
CUT_TEXT = "절개면"

DARK = 200                     # 이보다 어두우면 선(외곽선·곡선·글자·지시선)으로 본다
CUT_BAND = (0, 0, 1468, 300)   # 옛 절개면 글자·지시선이 있는 띠 (guideline 좌표)
GHOST_BOXES = (                # 잔상 영역 (guideline 좌표)
    (900, 500, 1280, 900),
    (880, 1220, 1300, 1550),
)
LEADER_GAP = 8                 # 지시선 끝과 외곽선 사이 간격
LABEL_RISE = 150               # 외곽선에서 글자 가운데까지 높이


def load_font(size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    raise SystemExit("한글 폰트를 찾지 못했습니다.")


def dark_mask(image: Image.Image) -> Image.Image:
    return image.convert("L").point(lambda v: 255 if v < DARK else 0)


def unlabelled(guide: Image.Image, source: Image.Image) -> Image.Image:
    """guideline.png와 같은 캔버스에 라벨 없는 원본만 놓은 그림."""
    base = Image.new("RGB", guide.size, (255, 255, 255))
    base.paste(source, SOURCE_OFFSET)
    return base


def erase_old_cut_labels(guide: Image.Image, base: Image.Image) -> Image.Image:
    """CUT_BAND만 원본 픽셀로 되돌린다. 그 밖(좌우 면 라벨)은 그대로 둔다."""
    frame = guide.copy()
    frame.paste(base.crop(CUT_BAND), CUT_BAND[:2])
    return frame


def remove_ghosts(frame: Image.Image) -> Image.Image:
    """잔상 영역에서 어두운 선 근처(2px)를 뺀 나머지를 흰색으로 만든다."""
    keep = dark_mask(frame).filter(ImageFilter.MaxFilter(5))
    white = Image.new("RGB", frame.size, (255, 255, 255))
    region = Image.new("L", frame.size, 0)
    draw = ImageDraw.Draw(region)
    for box in GHOST_BOXES:
        draw.rectangle(box, fill=255)
    erase = ImageChops.subtract(region, keep)
    return Image.composite(white, frame, erase)


def top_long_edge_middle(frame: Image.Image, side: int) -> tuple[int, int]:
    """한 반쪽 위쪽 긴 변의 가운데 (x, y). side=-1이면 왼쪽, +1이면 오른쪽.

    바깥 모서리에서 안쪽으로 훑으며 각 열의 가장 위 잉크를 따라간다. 긴 변이
    끝나는 자리는 선이 가운데 구멍 쪽으로 가파르게 꺾여 내려가는 곳이다.
    """
    band = frame.crop(CUT_BAND).convert("L")
    px = band.load()
    width, height = band.size

    def top(x: int) -> int | None:
        for y in range(height):
            if px[x, y] < DARK:
                return y
        return None

    half = range(0, width // 2) if side < 0 else range(width - 1, width // 2, -1)
    columns = [x for x in half if top(x) is not None]
    outer = columns[0]
    step = 1 if side < 0 else -1
    inner = outer
    x = outer
    while True:
        nxt = x + 4 * step
        if top(nxt) is None or top(nxt) - top(x) > 8:
            inner = x
            break
        x += step
    middle = (outer + inner) // 2
    return middle, top(middle)


def draw_cut_labels(canvas: Image.Image, frame: Image.Image, dy: int, font) -> list[tuple]:
    """새 절개면 글자와 지시선을 그리고, 그린 영역 상자(guideline 좌표)를 돌려준다."""
    draw = ImageDraw.Draw(canvas)
    boxes = []
    for side in (-1, +1):
        x, y = top_long_edge_middle(frame, side)
        text_y = y + dy - LABEL_RISE
        draw.text((x, text_y), CUT_TEXT, fill=INK, font=font, anchor="mm")
        line_top, line_bottom = text_y + FONT_SIZE // 2 + 8, y + dy - LEADER_GAP
        draw.line([(x, line_top), (x, line_bottom)], fill=LEADER, width=2)
        print(f"  절개면 지시선 → 긴 변 가운데 ({x}, {y}) (guideline 좌표)")
        boxes.append((x - 60, text_y - dy - 30, x + 60, line_bottom - dy + 2))
    return boxes


def changed_dark_pixels(before: Image.Image, after: Image.Image, skip: Image.Image) -> int:
    """skip이 아닌 자리에서, 어느 한쪽이라도 어두운데 값이 바뀐 픽셀 수."""
    changed = ImageChops.difference(before, after).convert("L").point(lambda v: 255 if v else 0)
    dark = ImageChops.lighter(dark_mask(before), dark_mask(after))
    hit = ImageChops.subtract(ImageChops.multiply(changed, dark), skip)
    return sum(hit.histogram()[1:])


def compare_image(guide: Image.Image, result: Image.Image, dy: int) -> Image.Image:
    gap = 40
    sheet = Image.new("RGB", (guide.width + gap + result.width, result.height), (255, 255, 255))
    sheet.paste(guide, (0, dy))
    sheet.paste(result, (guide.width + gap, 0))
    ImageDraw.Draw(sheet).line(
        [(guide.width + gap // 2, 0), (guide.width + gap // 2, sheet.height)],
        fill=(255, 0, 0), width=2,
    )
    return sheet


def main() -> None:
    guide = Image.open(GUIDE).convert("RGB")
    source = Image.open(SOURCE).convert("RGB")
    base = unlabelled(guide, source)

    # guideline.png = 원본 + 라벨이어야 원본 픽셀로 라벨을 지울 수 있다.
    labels = ImageChops.difference(guide, base).convert("L").point(lambda v: 255 if v > 8 else 0)
    if labels.crop((0, CUT_BAND[3], guide.width, 950)).getbbox() is not None:
        raise SystemExit("guideline.png가 원본 + 라벨이 아닙니다. SOURCE_OFFSET을 확인하세요.")

    frame = remove_ghosts(erase_old_cut_labels(guide, base))

    dy = (CANVAS[1] - guide.height) // 2
    canvas = Image.new("RGB", CANVAS, (255, 255, 255))
    canvas.paste(frame, (0, dy))
    new_boxes = draw_cut_labels(canvas, frame, dy, load_font(FONT_SIZE))

    DST.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(DST)
    COMPARE.parent.mkdir(parents=True, exist_ok=True)
    compare_image(guide, canvas, dy).save(COMPARE)
    print(f"{DST}  ({canvas.width}x{canvas.height}), 틀 세로 오프셋 {dy}")
    print(f"{COMPARE}")

    # ── 확인: 원본 대비 바뀐 어두운 픽셀 ────────────────────────────────
    after = canvas.crop((0, dy, guide.width, dy + guide.height))
    ghosts = Image.new("L", guide.size, 0)
    for box in GHOST_BOXES:
        ImageDraw.Draw(ghosts).rectangle(box, fill=255)
    text_areas = labels.copy()
    for box in new_boxes:
        ImageDraw.Draw(text_areas).rectangle(box, fill=255)
    outside = changed_dark_pixels(guide, after, ImageChops.lighter(ghosts, text_areas))
    inside = changed_dark_pixels(guide, after, ImageChops.invert(ghosts))
    print(f"잔상·글자 영역 밖에서 바뀐 어두운 픽셀: {outside}")
    print(f"잔상 영역 안에서 바뀐 어두운 픽셀: {inside}")


if __name__ == "__main__":
    main()
