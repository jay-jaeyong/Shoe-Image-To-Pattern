"""실험 3의 `open` 틀을 만든다 (R45).

inputs/guides/guideline_2x3.png → inputs/guides/guideline_2x3_open.png

가운데 구멍에서 가장 좁은 허리보다 아래쪽(앞코 쪽)의 안쪽 선(양옆 곡선과 평평한 바닥)만
흰색으로 지운다. 허리 위 발목 구멍 곡선, 바깥 외곽, 앞코 V, 절개면, 라벨과 지시선은 그대로다.
원본과 나란히 놓은 비교 이미지를 outputs/experiments/template_top/guide_open_compare.png에 쓰고,
지운 영역 밖에서 바뀐 어두운 픽셀 수를 출력한다(0이어야 한다).

    uv run python scripts/experiments/direct_color_pattern/make_open_guide.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

SOURCE = Path("inputs/guides/guideline_2x3.png")
DST = Path("inputs/guides/guideline_2x3_open.png")
COMPARE = Path("outputs/experiments/template_top/guide_open_compare.png")

DARK = 200                 # 이보다 어두우면 선으로 본다
HOLE_X = (480, 1000)       # 가운데 구멍의 양옆 곡선이 지나는 가로 범위 (바깥 외곽은 이 밖)
HOLE_Y = (480, 1400)       # 가운데 구멍의 세로 범위 (발목 구멍 아래부터 앞코 V 위까지)
MARGIN = 6                 # 지울 상자를 선 바깥으로 넓히는 폭 (안티앨리어싱 포함)


def _runs(px, y: int) -> list[tuple[int, int]]:
    cols = [x for x in range(*HOLE_X) if px[x, y] < DARK]
    if not cols:
        return []
    runs, start = [], cols[0]
    for a, b in zip(cols, cols[1:]):
        if b - a > 3:
            runs.append((start, a))
            start = b
    runs.append((start, cols[-1]))
    return runs


def erase_box(image: Image.Image) -> tuple[int, int, int, int]:
    """허리 아래 안쪽 선을 덮는 상자 (x0, y0, x1, y1). y0은 허리 바로 아래 행이다."""
    px = image.convert("L").load()
    pairs = {y: r for y in range(*HOLE_Y) if len(r := _runs(px, y)) == 2}
    if not pairs:
        raise SystemExit("가운데 구멍의 양옆 곡선을 찾지 못했습니다.")
    waist = min(pairs, key=lambda y: pairs[y][1][0] - pairs[y][0][1])

    bottom, left, right = waist, HOLE_X[1], HOLE_X[0]
    for y in range(waist + 1, HOLE_Y[1]):
        runs = _runs(px, y)
        if not runs:
            break                      # 평평한 바닥 아래의 빈 행
        bottom = y
        left, right = min(left, runs[0][0]), max(right, runs[-1][1])
    print(f"  허리 y={waist} (곡선 사이 {pairs[waist][1][0] - pairs[waist][0][1]}px), 바닥 y={bottom}")
    return left - MARGIN, waist + 1, right + MARGIN, bottom + MARGIN


def main() -> None:
    source = Image.open(SOURCE).convert("RGB")
    box = erase_box(source)
    opened = source.copy()
    ImageDraw.Draw(opened).rectangle(box, fill=(255, 255, 255))
    DST.parent.mkdir(parents=True, exist_ok=True)
    opened.save(DST)

    gap = 40
    sheet = Image.new("RGB", (source.width * 2 + gap, source.height), (255, 255, 255))
    sheet.paste(source, (0, 0))
    sheet.paste(opened, (source.width + gap, 0))
    ImageDraw.Draw(sheet).line([(source.width + gap // 2, 0), (source.width + gap // 2, sheet.height)],
                               fill=(255, 0, 0), width=2)
    COMPARE.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(COMPARE)

    changed = ImageChops.difference(source, opened).convert("L").point(lambda v: 255 if v else 0)
    dark = ImageChops.lighter(*(im.convert("L").point(lambda v: 255 if v < DARK else 0)
                                for im in (source, opened)))
    outside = Image.new("L", source.size, 255)
    ImageDraw.Draw(outside).rectangle(box, fill=0)
    hit = ImageChops.multiply(ImageChops.multiply(changed, dark), outside)
    print(f"{DST}  ({opened.width}x{opened.height}), 지운 상자 {box}")
    print(f"{COMPARE}")
    print(f"지운 영역 밖에서 바뀐 어두운 픽셀: {sum(hit.histogram()[1:])}")


if __name__ == "__main__":
    main()
