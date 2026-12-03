"""배경 정리 — 패턴 밖 배경에 떨어져 남은 가이드라인 라벨 글자와 지시선을 주변 배경색으로 지운다 (R8).

배경보다 어두운 픽셀의 연결 덩어리(8방향) 가운데 다음을 모두 만족하는 것만 지운다. 배경 밝기는
캔버스 가장자리 BORDER픽셀 띠의 중앙값으로 재고, 그보다 BACKGROUND_MARGIN 넘게 어두운 픽셀(단,
WHITE_LEVEL 미만)을 "흰색이 아닌 픽셀"로 본다. 투명도가 있으면 먼저 흰 바탕에 합친다.
  - 틀(가이드라인) 밖에 있다: 틀의 외곽선 안쪽(실루엣)을 결과 크기로 늘려, 덩어리가 실루엣에 한
    픽셀이라도 닿거나, 실루엣을 TEMPLATE_MARGIN(가로 폭 비율)만큼 넓힌 보호 구역 안에만 있으면
    지우지 않는다. 흰 원단은 배경과 구별되지 않아 그 위의 로고·구멍이 "본체와 떨어진 덩어리"로
    보이기 때문이다. 틀의 라벨 글자는 여백에 있고, 지시선은 외곽선 앞에서 멈추므로 실루엣에 닿지
    않고 보호 구역 밖으로 뻗어 나간다.
  - 캔버스 면적의 MAX_AREA_FRACTION 미만이다.
  - 패턴 본체와 떨어져 있다: 본체에서 SEPARATION 픽셀 안에 들지 않고, 본체 바깥(캔버스
    가장자리와 이어진 배경)에 있고, 일부라도 본체에서 MIN_REACH 픽셀 넘게 떨어져 있다. 본체는
    MAX_AREA_FRACTION 이상인 큰 덩어리들이다. 본체 안쪽 빈 자리에 놓인 덩어리와, 본체 가장자리
    바로 옆에만 있는 덩어리(흰 원단은 배경과 구별되지 않아 그 위의 구멍·자국이 이렇게 보인다)는
    패턴의 일부로 보고 지우지 않는다. 틀의 라벨 글자는 본체에서 100픽셀 넘게, 지시선은 한쪽 끝이
    본체 가까이에 있어도 다른 쪽 끝은 글자 옆까지 떨어져 있다.
  - 무채색이고 어둡다: 채도 폭(max(R,G,B) - min(R,G,B))이 MAX_CHROMA를 넘는 픽셀이
    MAX_CHROMATIC_FRACTION 이하이고, 평균 밝기가 MAX_LIGHTNESS 이하다(틀의 검은 라벨 글자와 회색
    지시선의 색 범위). 채도는 픽셀마다 본다. 평균색으로 보면 빨강과 청록이 붙은 덩어리도 회색이 된다.
하나라도 만족하지 않는 덩어리는 그대로 둔다. 본체 픽셀, 이미지 크기, 프레이밍은 바꾸지 않는다.

지운 자리(덩어리와 FRINGE 둘레)는 덩어리마다 주변 배경색으로 채운다. 모델 결과의 배경은 순백이
아니라 옅은 회색일 때가 많아 흰색으로 칠하면 흰 얼룩이 남기 때문이다. 배경색은 지운 자리 바로
바깥 RING픽셀 띠에서 흰색에 가까운 픽셀(다른 덩어리, 다른 지운 자리, 본체 근처는 뺌)의 채널별
중앙값이다. 그런 픽셀이 하나도 없으면 흰색으로 채운다.

그다음 패턴 본체에 붙은 가는 지시선도 지운다(erase_thin_lines). 틀 실루엣 밖에서 배경보다 THIN_LINE_MARGIN
넘게 어둡고 무채색이며 THIN_KERNEL 열기에서 사라지는 가는 픽셀의 덩어리 가운데, 길고 곧고 실루엣에서 멀리
뻗었고 둘레가 허공(흰색)인 것만 둘레 배경값을 번져 채워 지운다. 두꺼운 원단과 틀 안쪽은 건드리지 않는다.

외부 의존성 없이 Pillow만 쓴다. 덩어리는 행마다 흰색이 아닌 구간(run)을 찾아 위아래 행의
구간을 이어 붙여 만든다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

WHITE_LEVEL = 235          # R·G·B 중 가장 작은 값이 이보다 작으면 흰색이 아닌 픽셀
MAX_AREA_FRACTION = 0.005  # 이 비율 미만인 덩어리만 지울 수 있다. 이상이면 본체다
SEPARATION = 4             # 본체에서 이 거리(픽셀) 안에 드는 덩어리는 본체에 붙은 것으로 본다
MIN_REACH = 32             # 덩어리의 어느 부분도 본체에서 이보다 멀지 않으면 패턴의 일부로 본다
MAX_CHROMA = 40            # 픽셀의 max(R,G,B) - min(R,G,B)가 이보다 크면 유채색 픽셀
MAX_CHROMATIC_FRACTION = 0.05   # 덩어리에서 유채색 픽셀이 이 비율을 넘으면 지우지 않는다
# 덩어리 평균 밝기 (R+G+B)/3의 상한 (반올림하지 않고 비교). 틀의 라벨은 검은 글자(0)와 회색 지시선(150)이고,
# 기존 출력 62장에서 지운 라벨·지시선 덩어리는 최대 178이었다. 흰 메쉬 원단의 무늬 점은 193~200이다.
MAX_LIGHTNESS = 185
BORDER = 8                 # 배경 밝기를 재는 캔버스 가장자리 띠의 폭
BACKGROUND_MARGIN = 12     # 배경 밝기보다 이만큼 넘게 어두워야 흰색이 아닌 픽셀
TEMPLATE_MARGIN = 0.03     # 틀 실루엣을 넓히는 보호 여백 (결과 가로 폭 비율)
GUIDE_DARK = 200           # 틀에서 이보다 어두우면 선
GUIDE_LINE_FRACTION = 0.0005   # 틀의 선 덩어리 중 이 비율 이상인 것만 외곽선으로 본다 (라벨·지시선 제외)
FRINGE = 2                 # 지운 덩어리 둘레의 옅은 안티앨리어싱(흰색에 가까운 픽셀)도 이 거리까지 지운다
RING = 4                   # 배경색을 재는 띠의 폭 (지운 자리 바로 바깥)

# 본체에 붙은 가는 지시선 지우기 (erase_thin_lines)
THIN_KERNEL = 7            # 열기 커널 (홀수). 이보다 좁은 선(1~THIN_KERNEL-1픽셀)은 열기에서 사라진다
THIN_LINE_MARGIN = 60      # 배경 밝기보다 이만큼 넘게 어두워야 선 후보 (원단 가장자리의 옅은 그림자·박음질을 거른다)
THIN_MIN_LENGTH = 20       # 가는 덩어리의 가로·세로 중 긴 쪽이 이 픽셀 이상이어야 선으로 본다
THIN_STRAIGHT = 0.15       # 곧은 선: bbox의 짧은 변이 (긴 변 x 이 비율 + 3) 이하여야 한다 (들쭉날쭉한 원단 가장자리를 거른다)
THIN_NEIGHBOR = 4          # 선 둘레 이 폭의 띠를 보고,
THIN_MAX_NEIGHBOR_FRACTION = 0.5   # 그 띠에서 흰색이 아닌 픽셀이 이 비율을 넘으면 본체 가장자리의 자국이라 지우지 않는다
THIN_DIFFUSE = 20          # 지운 자리를 둘레 배경값으로 번져 채우는 횟수
THIN_FAR = 24              # 틀 실루엣에서 이만큼 넘게 떨어진 픽셀이
THIN_MIN_FAR_FRACTION = 0.5   # 선 덩어리의 이 비율 이상이어야 라벨 지시선으로 본다 (외곽선 바로 옆 자국과 구별)

WHITE = (255, 255, 255)
_RUN = re.compile(rb"[^\x00]+")

Run = tuple[int, int, int]   # (y, x0, x1), x1은 열린 경계


class GuideOutlineError(ValueError):
    """틀 이미지에서 외곽선을 찾지 못했다. 메시지는 로컬 안내뿐이라 CLI가 그대로 보여 줘도 된다."""


@dataclass
class CleanupResult:
    cleaned: Image.Image
    # 덩어리별 kind("blob": 떨어진 덩어리, "thin_line": 본체에 붙은 가는 선), bbox, area, mean_color, fill_color
    removed: list[dict] = field(default_factory=list)


def clean_background(image: Image.Image, guide: Image.Image) -> CleanupResult:
    """guide는 이 결과를 만들 때 보낸 틀 이미지다. 틀 안쪽과 그 둘레는 지우지 않는다."""
    rgb = _flatten(image)
    detached = _erase_detached_blobs(rgb, guide)
    if detached is None:   # 패턴 본체가 없으면 지울 배경도 없다
        return CleanupResult(rgb.copy(), [])
    cleaned, lines = erase_thin_lines(detached.cleaned, guide)
    return CleanupResult(cleaned, detached.removed + lines)


def _erase_detached_blobs(rgb: Image.Image, guide: Image.Image) -> CleanupResult | None:
    """본체와 떨어진 라벨 덩어리를 지운다. 패턴 본체가 없으면 None."""
    width, height = rgb.size
    r, g, b = rgb.split()
    lowest = ImageChops.darker(r, ImageChops.darker(g, b))
    level = min(WHITE_LEVEL, _border_median(lowest) - BACKGROUND_MARGIN)
    non_white = lowest.point(lambda v: 255 if v < level else 0)

    max_area = MAX_AREA_FRACTION * width * height
    blobs = _components(non_white)
    body = [runs for runs in blobs if _area(runs) >= max_area]
    if not body:
        return None

    silhouette = template_silhouette(guide, (width, height))
    on_template = silhouette.tobytes()
    in_margin = _dilate_coarse(silhouette, round(TEMPLATE_MARGIN * width)).tobytes()
    body_mask = _mask((width, height), (run for runs in body for run in runs))
    near_body = body_mask.filter(ImageFilter.MaxFilter(2 * SEPARATION + 1))
    near = near_body.tobytes()
    within_reach = _dilate_coarse(body_mask, MIN_REACH).tobytes()
    outside = _border_connected(ImageChops.invert(near_body)).tobytes()
    channels = (r.tobytes(), g.tobytes(), b.tobytes())
    chroma = ImageChops.subtract(ImageChops.lighter(r, ImageChops.lighter(g, b)), lowest)
    chromatic = chroma.point(lambda v: 1 if v > MAX_CHROMA else 0).tobytes()

    removed: list[dict] = []
    removed_blobs: list[list[Run]] = []
    for runs in blobs:
        area = _area(runs)
        if area >= max_area:
            continue
        if any(on_template[y * width + x0:y * width + x1].strip(b"\x00") for y, x0, x1 in runs):
            continue
        if not any(b"\x00" in in_margin[y * width + x0:y * width + x1] for y, x0, x1 in runs):
            continue
        if any(near[y * width + x0:y * width + x1].strip(b"\x00") for y, x0, x1 in runs):
            continue
        if not any(b"\x00" in within_reach[y * width + x0:y * width + x1] for y, x0, x1 in runs):
            continue
        y, x0, _ = runs[0]
        if not outside[y * width + x0]:
            continue
        totals = [sum(sum(ch[y * width + a:y * width + z]) for y, a, z in runs) for ch in channels]
        colourful = sum(sum(chromatic[y * width + a:y * width + z]) for y, a, z in runs)
        if colourful > MAX_CHROMATIC_FRACTION * area or sum(totals) / (3 * area) > MAX_LIGHTNESS:
            continue
        mean = tuple(round(total / area) for total in totals)
        removed_blobs.append(runs)
        removed.append({
            "kind": "blob",
            "bbox": (min(a for _, a, _ in runs), min(y for y, _, _ in runs),
                     max(z for _, _, z in runs), max(y for y, _, _ in runs) + 1),
            "area": area,
            "mean_color": mean,
        })

    if not removed:
        return CleanupResult(rgb.copy(), [])
    removed_mask = _mask((width, height), (run for runs in removed_blobs for run in runs))
    # 둘레는 흰색에 가까운 픽셀만 지운다. 남기기로 한 다른 덩어리의 픽셀, 본체 근처, 틀 실루엣
    # 안쪽(흰 원단일 수 있다)은 칠하지 않는다.
    keep = ImageChops.lighter(near_body, silhouette)
    allowed = ImageChops.multiply(ImageChops.lighter(ImageChops.invert(non_white), removed_mask),
                                  ImageChops.invert(keep))
    # 배경색 표본에서 뺄 자리: 흰색이 아닌 픽셀, 모든 지운 자리와 그 둘레, 본체 근처.
    not_sample = ImageChops.lighter(ImageChops.lighter(non_white, near_body),
                                    removed_mask.filter(ImageFilter.MaxFilter(2 * FRINGE + 1)))
    cleaned = rgb.copy()
    pad = FRINGE + RING + 1
    for runs, blob in zip(removed_blobs, removed):
        x0, y0, x1, y1 = blob["bbox"]
        box = (max(x0 - pad, 0), max(y0 - pad, 0), min(x1 + pad, width), min(y1 + pad, height))
        own = _mask((width, height), runs).crop(box)
        erase = ImageChops.multiply(own.filter(ImageFilter.MaxFilter(2 * FRINGE + 1)), allowed.crop(box))
        ring = ImageChops.multiply(own.filter(ImageFilter.MaxFilter(2 * (FRINGE + RING) + 1)),
                                   ImageChops.invert(not_sample.crop(box)))
        fill = WHITE
        if ring.getbbox() is not None:
            fill = tuple(round(v) for v in ImageStat.Stat(rgb.crop(box), ring).median)
        blob["fill_color"] = fill
        local = cleaned.crop(box)
        cleaned.paste(Image.composite(Image.new("RGB", local.size, fill), local, erase), box[:2])

    # 확인: 크기는 같고, 바뀐 픽셀은 모두 본체 밖이고 틀 실루엣 밖이다 (본체에 붙은 선은 다음 단계가 지운다).
    assert cleaned.size == rgb.size
    changed = _changed_mask(cleaned, rgb)
    assert ImageChops.multiply(changed, body_mask).getbbox() is None, "배경 정리가 패턴 본체를 바꿨습니다"
    assert ImageChops.multiply(changed, silhouette).getbbox() is None, "배경 정리가 틀 안쪽을 바꿨습니다"
    return CleanupResult(cleaned, removed)


def erase_thin_lines(image: Image.Image, guide: Image.Image, *, kernel: int = THIN_KERNEL,
                     line_margin: int = THIN_LINE_MARGIN,
                     min_length: int = THIN_MIN_LENGTH) -> tuple[Image.Image, list[dict]]:
    """(지운 결과, 지운 선 덩어리들의 기록). 바뀐 픽셀은 모두 실루엣 밖이고 열기에서 살아남은 두꺼운 부분 밖이다.

    기록은 덩어리 기록(clean_background의 removed)과 같은 모양이고 kind가 "thin_line"이다.
    """
    rgb = _flatten(image)
    width, height = rgb.size
    r, g, b = rgb.split()
    lowest = ImageChops.darker(r, ImageChops.darker(g, b))
    level = min(WHITE_LEVEL, _border_median(lowest) - line_margin)
    dark = lowest.point(lambda v: 255 if v < level else 0)
    loose = lowest.point(lambda v: 255 if v < min(WHITE_LEVEL, _border_median(lowest) - BACKGROUND_MARGIN) else 0)
    thick = dark.filter(ImageFilter.MinFilter(kernel)).filter(ImageFilter.MaxFilter(kernel))
    silhouette = template_silhouette(guide, (width, height))
    chroma = ImageChops.subtract(ImageChops.lighter(r, ImageChops.lighter(g, b)), lowest)
    grey = chroma.point(lambda v: 0 if v > MAX_CHROMA else 255)
    thin = ImageChops.multiply(ImageChops.multiply(ImageChops.subtract(dark, thick), grey),
                               ImageChops.invert(silhouette))

    far_mask = ImageChops.invert(_dilate_coarse(silhouette, THIN_FAR))
    lines = []
    for runs in _components(thin):
        x0, x1 = min(a for _, a, _ in runs), max(z for _, _, z in runs)
        y0, y1 = min(y for y, _, _ in runs), max(y for y, _, _ in runs) + 1
        length = max(x1 - x0, y1 - y0)
        if length < min_length:
            continue
        # 둘레 띠에서 (선 자신을 뺀) 흰색이 아닌 픽셀의 비율: 허공에 놓인 선은 낮고, 본체 가장자리의 자국은 높다.
        box = (max(x0 - THIN_NEIGHBOR - 1, 0), max(y0 - THIN_NEIGHBOR - 1, 0),
               min(x1 + THIN_NEIGHBOR + 1, width), min(y1 + THIN_NEIGHBOR + 1, height))
        own = _mask((width, height), runs).crop(box)
        band = ImageChops.subtract(own.filter(ImageFilter.MaxFilter(2 * THIN_NEIGHBOR + 1)), own)
        band_count = band.histogram()[255]
        dark_count = ImageChops.multiply(band, loose.crop(box)).histogram()[255]
        neighbor = dark_count / band_count if band_count else 0.0
        far_count = ImageChops.multiply(own, far_mask.crop(box)).histogram()[255]
        straight_ok = min(x1 - x0, y1 - y0) <= THIN_STRAIGHT * length + 3
        if neighbor <= THIN_MAX_NEIGHBOR_FRACTION and far_count >= THIN_MIN_FAR_FRACTION * _area(runs) and straight_ok:
            lines.append((runs, (x0, y0, x1, y1)))
    if not lines:
        return rgb.copy(), []

    lines_mask = _mask((width, height), (run for runs, _ in lines for run in runs))
    # 둘레의 옅은 안티앨리어싱도 지우되, 본체(두꺼운 부분)와 틀 안쪽은 칠하지 않는다.
    allowed = ImageChops.multiply(ImageChops.invert(thick), ImageChops.invert(silhouette))
    # 배경색 표본: 어둡지 않은 픽셀 중 지운 자리와 그 둘레, 틀 근처를 뺀 것.
    not_sample = ImageChops.lighter(ImageChops.lighter(dark, silhouette),
                                    lines_mask.filter(ImageFilter.MaxFilter(2 * FRINGE + 1)))
    cleaned = rgb.copy()
    removed = []
    pad = FRINGE + RING + 1
    for runs, (x0, y0, x1, y1) in lines:
        box = (max(x0 - pad, 0), max(y0 - pad, 0), min(x1 + pad, width), min(y1 + pad, height))
        own = _mask((width, height), runs).crop(box)
        erase = ImageChops.multiply(own.filter(ImageFilter.MaxFilter(2 * FRINGE + 1)), allowed.crop(box))
        known = ImageChops.invert(ImageChops.lighter(not_sample.crop(box), erase))   # 배경색을 믿을 수 있는 픽셀
        ring = ImageChops.multiply(own.filter(ImageFilter.MaxFilter(2 * (FRINGE + RING) + 1)), known)
        if ring.getbbox() is None:
            fill = WHITE
        else:
            fill = tuple(round(v) for v in ImageStat.Stat(rgb.crop(box), ring).median)
        removed.append({
            "kind": "thin_line",
            "bbox": (x0, y0, x1, y1),
            "area": _area(runs),
            "mean_color": tuple(round(v) for v in ImageStat.Stat(rgb.crop(box), own).mean),
            "fill_color": fill,
        })
        # 지운 자리는 둘레 배경값을 번져 채운다 (긴 선이 그림자 위를 지나도 이음매가 보이지 않게).
        work = Image.composite(rgb.crop(box), Image.new("RGB", own.size, fill), known)
        for _ in range(THIN_DIFFUSE):
            work = Image.composite(work.filter(ImageFilter.BoxBlur(2)), work, erase)
        local = cleaned.crop(box)
        cleaned.paste(Image.composite(work, local, erase), box[:2])

    changed = _changed_mask(cleaned, rgb)
    assert ImageChops.multiply(changed, silhouette).getbbox() is None, "가는 선 지우기가 틀 안쪽을 바꿨습니다"
    assert ImageChops.multiply(changed, thick).getbbox() is None, "가는 선 지우기가 두꺼운 부분을 바꿨습니다"
    return cleaned, removed


def template_silhouette(guide: Image.Image, size: tuple[int, int]) -> Image.Image:
    """틀의 외곽선과 그 안쪽을 255로 칠한 마스크를 size로 늘린 것.

    틀에서 어두운 선 덩어리 가운데 큰 것(외곽선)만 남기고, 캔버스 가장자리와 이어진 바깥을 뺀
    나머지가 실루엣이다. 틀 자신의 라벨 글자와 지시선은 작은 덩어리라 빠진다.
    """
    dark = _flatten(guide).convert("L").point(lambda v: 255 if v < GUIDE_DARK else 0)
    min_area = GUIDE_LINE_FRACTION * dark.width * dark.height
    lines = _mask(dark.size, (run for runs in _components(dark) if _area(runs) >= min_area for run in runs))
    if lines.getbbox() is None:
        raise GuideOutlineError("가이드라인에서 외곽선을 찾지 못했습니다. 배경 정리에는 외곽선이 그려진 틀이 "
                                "필요합니다. --guide로 준 파일을 확인하세요.")
    silhouette = ImageChops.invert(_border_connected(ImageChops.invert(lines)))
    return silhouette.resize(size, Image.NEAREST)


def _flatten(image: Image.Image) -> Image.Image:
    """투명도가 있으면 흰 바탕에 합친 RGB. 판정 화면(make_judging)과 같은 방식이다."""
    if image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        flat = Image.new("RGB", rgba.size, WHITE)
        flat.paste(rgba, mask=rgba.getchannel("A"))
        return flat
    return image.convert("RGB")


def _border_median(channel: Image.Image) -> int:
    """캔버스 가장자리 BORDER픽셀 띠의 중앙값. 작은 이미지면 띠가 이미지 전체가 된다."""
    width, height = channel.size
    band = Image.new("L", channel.size, 255)
    if width > 2 * BORDER and height > 2 * BORDER:
        ImageDraw.Draw(band).rectangle((BORDER, BORDER, width - BORDER - 1, height - BORDER - 1), fill=0)
    return int(ImageStat.Stat(channel, band).median[0])


def _changed_mask(a: Image.Image, b: Image.Image) -> Image.Image:
    """어느 채널이든 1이라도 다른 픽셀이 255인 마스크."""
    dr, dg, db = ImageChops.difference(a, b).split()
    return ImageChops.lighter(dr, ImageChops.lighter(dg, db)).point(lambda v: 255 if v else 0)


def _area(runs: list[Run]) -> int:
    return sum(x1 - x0 for _, x0, x1 in runs)


def _dilate_coarse(mask: Image.Image, radius: int, factor: int = 4) -> Image.Image:
    """mask를 적어도 radius픽셀 넓힌다. 1/factor로 줄여 계산하므로 radius보다 factor픽셀 안쪽만큼 더
    넓어질 수 있다(보수적).

    shortcut: 큰 반경의 MaxFilter는 원본 크기에서 느려 줄여서 계산한다. 경계 판정이 몇 픽셀
    단위로 중요해지면 거리 변환으로 바꾼다.
    """
    small = mask.reduce(factor).point(lambda v: 255 if v else 0)
    small = small.filter(ImageFilter.MaxFilter(2 * -(-radius // factor) + 1))
    return small.resize(mask.size, Image.NEAREST)


def _mask(size: tuple[int, int], runs) -> Image.Image:
    width = size[0]
    buf = bytearray(size[0] * size[1])
    for y, x0, x1 in runs:
        buf[y * width + x0:y * width + x1] = b"\xff" * (x1 - x0)
    return Image.frombytes("L", size, bytes(buf))


def _row_runs(mask: Image.Image) -> list[list[tuple[int, int]]]:
    width, height = mask.size
    data = mask.tobytes()
    return [[(m.start() - y * width, m.end() - y * width) for m in _RUN.finditer(data, y * width, (y + 1) * width)]
            for y in range(height)]


def _label(rows: list[list[tuple[int, int]]], diagonal: bool = True) -> tuple[list[int], list[list[int]]]:
    """행별 구간에 번호를 매기고, 닿는 구간끼리 합친다. (부모 배열, 행별 구간 번호).

    diagonal=True면 8방향(덩어리), False면 4방향(배경 채우기)으로 잇는다. 8방향 선이 감싼 안쪽은
    4방향으로 채운 바깥과 이어지지 않는다.
    """
    touch = 0 if diagonal else 1
    parent: list[int] = []

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    ids: list[list[int]] = []
    previous: list[tuple[int, int]] = []
    previous_ids: list[int] = []
    for runs in rows:
        row_ids = []
        j = 0
        for x0, x1 in runs:
            n = len(parent)
            parent.append(n)
            row_ids.append(n)
            # 윗줄 구간과 합친다. 8방향은 [x0 - 1, x1 + 1)과, 4방향은 [x0, x1)과 겹치는 구간.
            while j < len(previous) and previous[j][1] < x0 + touch:
                j += 1
            k = j
            while k < len(previous) and previous[k][0] <= x1 - touch:
                a, c = find(previous_ids[k]), find(n)
                if a != c:
                    parent[c] = a
                k += 1
        ids.append(row_ids)
        previous, previous_ids = runs, row_ids
    return [find(i) for i in range(len(parent))], ids


def _components(mask: Image.Image) -> list[list[Run]]:
    rows = _row_runs(mask)
    roots, ids = _label(rows)
    groups: dict[int, list[Run]] = {}
    for y, (runs, row_ids) in enumerate(zip(rows, ids)):
        for (x0, x1), i in zip(runs, row_ids):
            groups.setdefault(roots[i], []).append((y, x0, x1))
    return list(groups.values())


def _border_connected(free: Image.Image) -> Image.Image:
    """free(255인 자리) 가운데 캔버스 가장자리와 4방향으로 이어진 영역만 255인 마스크."""
    width, height = free.size
    rows = _row_runs(free)
    roots, ids = _label(rows, diagonal=False)
    border = set()
    for y, (runs, row_ids) in enumerate(zip(rows, ids)):
        for (x0, x1), i in zip(runs, row_ids):
            if y in (0, height - 1) or x0 == 0 or x1 == width:
                border.add(roots[i])
    return _mask(free.size, ((y, x0, x1) for y, (runs, row_ids) in enumerate(zip(rows, ids))
                             for (x0, x1), i in zip(runs, row_ids) if roots[i] in border))
