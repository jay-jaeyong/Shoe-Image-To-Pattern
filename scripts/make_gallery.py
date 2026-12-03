#!/usr/bin/env python3
"""바로 생성 결과를 한 장의 HTML로 모아 봅니다.

<출력 루트>/gallery.html에 신발마다 한 구역을 만듭니다. 실행 폴더(defs-01-1, defs-01-2 …)는 끝의
-<회차>를 떼어 신발(defs-01)로 묶습니다. 구역 맨 위에는 inputs/photos/<신발>/의 입력 사진 네 장을
작게 보이고, 실행마다 배경 정리 전 원본과 정리 후 결과를 나란히 놓습니다. 이미지는 상대 경로로
가리키므로 외부 자원이 없습니다. 이미지를 누르면 크게 볼 수 있습니다(휠·+/- 확대 축소, 끌어서 이동,
Esc로 닫기).

    uv run python scripts/make_gallery.py [--root outputs/defs_v2] [--photos inputs/photos]
"""

from __future__ import annotations

import argparse
import html
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# 확대 오버레이는 판정 화면과 같은 코드를 쓴다 (.card img를 누르면 열린다).
from scripts.experiments.direct_color_pattern.make_judging import _ZOOM_SCRIPT  # noqa: E402

RAW = "color_pattern_direct/step_1_direct_unfold_raw_01.png"
CLEANED = "color_pattern_direct/step_1_direct_unfold_generated_01.png"
VIEWS = ("lateral", "medial", "heel", "top")
EXTENSIONS = ("webp", "jpg", "jpeg", "png")

_STYLE = """
body { font-family: sans-serif; margin: 24px; }
section { border-top: 2px solid #999; padding: 12px 0 24px; }
.photos, .run { display: flex; gap: 16px; align-items: flex-start; flex-wrap: wrap; }
.photos figure img { width: 140px; }
.run figure img { width: 420px; }
figure { margin: 0; }
figcaption { font-size: 13px; color: #444; }
.card img { border: 1px solid #ddd; cursor: zoom-in; }
.missing { width: 420px; padding: 40px 0; text-align: center; color: #a00; border: 1px dashed #a00; }
#zoom { position: fixed; inset: 0; background: rgba(20, 20, 20, 0.92); display: none;
        overflow: hidden; z-index: 10; }
#zoom.open { display: block; }
#zoom-img { position: absolute; left: 0; top: 0; transform-origin: 0 0; cursor: grab;
            user-select: none; -webkit-user-drag: none; max-width: none; }
#zoom-img.dragging { cursor: grabbing; }
#zoom-bar { position: fixed; top: 12px; right: 12px; display: flex; gap: 6px; z-index: 11; }
#zoom-bar button { font-size: 18px; min-width: 40px; padding: 4px 10px; }
"""

_OVERLAY = (
    '<div id="zoom" role="dialog" aria-label="이미지 확대"><div id="zoom-bar">'
    '<button id="zoom-in" type="button" aria-label="확대">+</button>'
    '<button id="zoom-out" type="button" aria-label="축소">−</button>'
    '<button id="zoom-fit" type="button">맞춤</button>'
    '<button id="zoom-close" type="button" aria-label="닫기">닫기 ✕</button>'
    '</div><img id="zoom-img" alt="확대 이미지" draggable="false"></div>\n'
)


def _shoe_of(run: str) -> str:
    """실행 폴더 이름에서 끝의 -<회차>를 뗀다 (defs-01-2 → defs-01)."""
    return re.sub(r"-\d+$", "", run)


def _figure(src: str, caption: str) -> str:
    return (f'<figure class="card"><img src="{html.escape(src)}" alt="{html.escape(caption)}" loading="lazy">'
            f"<figcaption>{html.escape(caption)}</figcaption></figure>")


def _image_or_missing(root: Path, run: str, rel: str, caption: str) -> str:
    if (root / run / rel).is_file():
        return _figure(f"{run}/{rel}", caption)
    return f'<figure><div class="missing">없음</div><figcaption>{html.escape(caption)}</figcaption></figure>'


def _photos(root: Path, photos_root: Path, shoe: str) -> str:
    figures = []
    for view in VIEWS:
        path = next((photos_root / shoe / f"{view}.{ext}" for ext in EXTENSIONS
                     if (photos_root / shoe / f"{view}.{ext}").is_file()), None)
        if path is not None:
            figures.append(_figure(Path(os.path.relpath(path, root)).as_posix(), view))
    return f'<div class="photos">{"".join(figures) or "입력 사진을 찾지 못했습니다"}</div>'


def write_gallery(root: Path, photos_root: Path) -> Path:
    """root 아래 실행 폴더들을 신발별로 묶은 gallery.html을 쓰고 그 경로를 돌려준다."""
    root, photos_root = Path(root), Path(photos_root)
    runs = sorted(p.name for p in root.iterdir() if (p / "color_pattern_direct").is_dir())
    shoes: dict[str, list[str]] = {}
    for run in runs:
        shoes.setdefault(_shoe_of(run), []).append(run)

    sections = []
    for shoe, shoe_runs in shoes.items():
        rows = "".join(
            f"<h3>{html.escape(run)}</h3><div class=\"run\">"
            + _image_or_missing(root, run, RAW, f"{run} 정리 전 원본")
            + _image_or_missing(root, run, CLEANED, f"{run} 정리 후 결과")
            + "</div>"
            for run in shoe_runs
        )
        sections.append(f"<section><h2>{html.escape(shoe)}</h2>{_photos(root, photos_root, shoe)}{rows}</section>\n")

    page = (
        '<!doctype html>\n<html lang="ko"><head><meta charset="utf-8">'
        f"<title>결과 — {html.escape(root.name)}</title>\n<style>{_STYLE}</style></head><body>\n"
        f"<h1>{html.escape(root.name)}</h1>\n"
        "<p>신발마다 입력 사진 네 장, 실행마다 배경 정리 전 원본(왼쪽)과 정리 후 결과(오른쪽)입니다. "
        "이미지를 누르면 크게 볼 수 있습니다 (휠·+/- 확대 축소, 끌어서 이동, Esc로 닫기).</p>\n"
        + "".join(sections) + _OVERLAY + f"<script>{_ZOOM_SCRIPT}</script>\n</body></html>\n"
    )
    out = root / "gallery.html"
    out.write_text(page, encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="바로 생성 결과 갤러리 HTML을 만듭니다.")
    parser.add_argument("--root", default="outputs/defs_v2", help="실행 폴더들이 있는 출력 루트")
    parser.add_argument("--photos", default="inputs/photos", help="신발별 입력 사진 폴더의 상위 폴더")
    args = parser.parse_args(argv)
    if not Path(args.root).is_dir():
        parser.error(f"출력 루트가 없습니다: {args.root}")
    print(write_gallery(Path(args.root), Path(args.photos)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
