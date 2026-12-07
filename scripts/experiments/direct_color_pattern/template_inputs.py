"""실험 3(template_top)의 입력 조립 (R46).

운영 서비스(photo_input, color_pattern_direct)는 바꾸지 않는다(D9). heel 원본 대신 사용자가
자른 inputs/crops/<신발>/heel_lateral.png·heel_medial.png를 넣고, top 조건이면 한 짝만 남긴
inputs/crops/<신발>/top.png를 더한다.

순서: lateral, medial, heel 바깥쪽 절반, heel 안쪽 절반, (top), GUIDE_LABEL, 틀, 프롬프트.

실험 4(v2_template)는 자른 사진을 쓰지 않는다. photo_input.resolve()가 고른 lateral, medial,
heel, top을 그대로 보낸다(side_heel_top_photos, D14).
"""

from __future__ import annotations

from pathlib import Path

from services.color_pattern import photo_input
from services.utils import images

HEEL_LATERAL_LABEL = "뒤쪽에서 본 모습(heel)의 바깥쪽(lateral) 절반"
HEEL_MEDIAL_LABEL = "뒤쪽에서 본 모습(heel)의 안쪽(medial) 절반"

_VIEW = dict(photo_input.VIEW_LABELS)
_NAMES = {
    _VIEW["lateral"]: "lateral",
    _VIEW["medial"]: "medial",
    HEEL_LATERAL_LABEL: "heel_lateral",
    HEEL_MEDIAL_LABEL: "heel_medial",
    _VIEW["heel"]: "heel",
    _VIEW["top"]: "top",
}


def input_name(label: str) -> str:
    """입력 해시 기록에 쓰는 짧은 이름."""
    return _NAMES[label]


def template_photos(photos: list[tuple[str, Path]], crop_dir: Path, with_top: bool) -> list[tuple[str, Path]]:
    """(라벨, 경로)를 R46 순서로. 파일이 없으면 API를 부르기 전에 FileNotFoundError."""
    sides = {label: path for label, path in photos if label in (_VIEW["lateral"], _VIEW["medial"])}
    wanted = [(_VIEW["lateral"], sides.get(_VIEW["lateral"])), (_VIEW["medial"], sides.get(_VIEW["medial"])),
              (HEEL_LATERAL_LABEL, Path(crop_dir) / "heel_lateral.png"),
              (HEEL_MEDIAL_LABEL, Path(crop_dir) / "heel_medial.png")]
    if with_top:
        wanted.append((_VIEW["top"], Path(crop_dir) / "top.png"))
    missing = [label for label, path in wanted if path is None or not Path(path).is_file()]
    if missing:
        raise FileNotFoundError(f"실험 3 입력이 없습니다 ({crop_dir}): {', '.join(missing)}")
    return wanted


def side_heel_top_photos(photos: list[tuple[str, Path]]) -> list[tuple[str, Path]]:
    """실험 4(R55): photo_input.resolve()가 고른 lateral, medial, heel, top을 이 순서로. front는 뺀다.

    사진은 가공하지 않는다. 하나라도 없으면 API를 부르기 전에 FileNotFoundError.
    """
    found = dict(photos)
    wanted = [_VIEW[name] for name in ("lateral", "medial", "heel", "top")]
    missing = [label for label in wanted if label not in found]
    if missing:
        raise FileNotFoundError(f"실험 4 입력 사진이 없습니다: {', '.join(missing)}")
    return [(label, found[label]) for label in wanted]


def build_parts(photos: list[tuple[str, Path]], guide_path: Path, prompt: str) -> list:
    """[라벨, 이미지] 쌍을 photos 순서대로, 이어서 GUIDE_LABEL, 틀, 프롬프트."""
    parts: list = []
    for label, path in photos:
        parts.append(images.label(label))
        parts.append(images.load(path))
    parts += [photo_input.GUIDE_LABEL, images.load(guide_path), prompt]
    return parts
