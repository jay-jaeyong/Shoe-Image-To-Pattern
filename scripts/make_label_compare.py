#!/usr/bin/env python3
"""라벨 있는 틀과 라벨 없는 틀의 결과를 나란히 보는 페이지를 만듭니다.

outputs/label_compare/index.html에 신발마다 한 구역을 만듭니다. 구역 맨 위에는 입력 사진 네 장을
작게 보이고, 회차마다 세 장을 나란히 놓습니다: 라벨 있는 틀의 원본, 그 배경 정리 결과(운영),
라벨 없는 틀의 원본(배경 정리 없음).
  라벨 있는 틀: outputs/label_compare/labeled/<신발>-<회차>/color_pattern_direct/...
               defs-* 신발은 outputs/defs_v2/<신발>-<회차>/color_pattern_direct/...
  라벨 없는 틀: outputs/label_compare/nolabel/<신발>-<회차>/raw.png
없는 파일은 "없음"으로 표시합니다. 이미지는 상대 경로로 가리키고, 누르면 크게 볼 수 있습니다.

    uv run python scripts/make_label_compare.py
"""

from __future__ import annotations

import argparse
import html
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.make_gallery import (  # noqa: E402
    _OVERLAY, _STYLE, _ZOOM_SCRIPT, CLEANED, RAW, _figure, _photos, _shoe_of,
)

ROOT = Path("outputs/label_compare")
DEFS_ROOT = Path("outputs/defs_v2")
PHOTOS_ROOT = Path("inputs/photos")
NOLABEL_RAW = "raw.png"
_RUN = re.compile(r"^(.+)-(\d+)$")


def _cell(root: Path, path: Path, caption: str) -> str:
    if path.is_file():
        return _figure(Path(os.path.relpath(path, root)).as_posix(), caption)
    return f'<figure><div class="missing">없음</div><figcaption>{html.escape(caption)}</figcaption></figure>'


def _run_names(*folders: Path) -> set[str]:
    return {p.name for folder in folders if folder.is_dir() for p in folder.iterdir()
            if p.is_dir() and _RUN.match(p.name)}


def write_compare(root: Path = ROOT, defs_root: Path = DEFS_ROOT, photos_root: Path = PHOTOS_ROOT) -> Path:
    """root/index.html을 쓰고 그 경로를 돌려준다."""
    root, defs_root, photos_root = Path(root), Path(defs_root), Path(photos_root)
    labeled_root, nolabel_root = root / "labeled", root / "nolabel"
    runs = sorted(_run_names(labeled_root, nolabel_root, defs_root),
                  key=lambda run: (_shoe_of(run), int(_RUN.match(run).group(2))))
    shoes: dict[str, list[str]] = {}
    for run in runs:
        shoes.setdefault(_shoe_of(run), []).append(run)

    sections = []
    for shoe, shoe_runs in shoes.items():
        rows = []
        for run in shoe_runs:
            labeled = (defs_root if shoe.startswith("defs-") else labeled_root) / run
            rows.append(
                f"<h3>{html.escape(run)}</h3><div class=\"run\">"
                + _cell(root, labeled / RAW, f"{run} 라벨 있는 틀 원본")
                + _cell(root, labeled / CLEANED, f"{run} 라벨 있는 틀 배경 정리 (운영)")
                + _cell(root, nolabel_root / run / NOLABEL_RAW, f"{run} 라벨 없는 틀 원본")
                + "</div>")
        sections.append(f"<section><h2>{html.escape(shoe)}</h2>{_photos(root, photos_root, shoe)}"
                        f"{''.join(rows)}</section>\n")

    page = (
        '<!doctype html>\n<html lang="ko"><head><meta charset="utf-8">'
        f"<title>라벨 있는 틀 / 라벨 없는 틀</title>\n<style>{_STYLE}</style></head><body>\n"
        "<h1>라벨 있는 틀 / 라벨 없는 틀</h1>\n"
        "<p>회차마다 왼쪽부터 라벨 있는 틀의 원본, 그 배경 정리 결과(운영), 라벨 없는 틀의 원본(배경 정리 "
        "안 함)입니다. 이미지를 누르면 크게 볼 수 있습니다 (휠·+/- 확대 축소, 끌어서 이동, Esc로 닫기).</p>\n"
        + "".join(sections) + _OVERLAY + f"<script>{_ZOOM_SCRIPT}</script>\n</body></html>\n"
    )
    out = root / "index.html"
    root.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="라벨 있는 틀/없는 틀 비교 페이지를 만듭니다.")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--defs-root", default=str(DEFS_ROOT))
    parser.add_argument("--photos", default=str(PHOTOS_ROOT))
    args = parser.parse_args(argv)
    print(write_compare(Path(args.root), Path(args.defs_root), Path(args.photos)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
