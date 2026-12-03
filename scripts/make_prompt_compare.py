#!/usr/bin/env python3
"""프롬프트 변경 전과 후의 운영 색상 패턴을 나란히 보는 페이지를 만듭니다.

outputs/prompt_compare/index.html에 신발마다 한 구역을 만들고, 맨 위에 입력 사진 네 장을 작게 보인 뒤
회차마다 세 장을 나란히 놓습니다. 모두 배경 정리 결과입니다.
  이전 프롬프트(이번 수정 전 운영 프롬프트): outputs/label_compare/labeled/<신발>-<회차>/color_pattern_direct/...
                defs-* 신발은 outputs/defs_v2/<신발>-<회차>/color_pattern_direct/...
  왼쪽 신발 프롬프트(입력 사진 네 장이 같은 왼쪽 신발이라는 전제만 넣은 것): outputs/prompt_compare/new/<신발>-<회차>/...
  최종 프롬프트(발등 연결·끈 제외 문장까지 넣은 것): outputs/prompt_compare/final/<신발>-<회차>/... (--final)
없는 파일은 "없음"으로 표시합니다. 이미지는 상대 경로로 가리키고, 누르면 크게 볼 수 있습니다.

    uv run python scripts/make_prompt_compare.py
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
    _OVERLAY, _STYLE, _ZOOM_SCRIPT, CLEANED, _figure, _photos, _shoe_of,
)

ROOT = Path("outputs/prompt_compare")
FINAL = ROOT / "final"
OLD_LABELED = Path("outputs/label_compare/labeled")
OLD_DEFS = Path("outputs/defs_v2")
PHOTOS_ROOT = Path("inputs/photos")
_RUN = re.compile(r"^(.+)-(\d+)$")


def _cell(root: Path, path: Path, caption: str) -> str:
    if path.is_file():
        return _figure(Path(os.path.relpath(path, root)).as_posix(), caption)
    return f'<figure><div class="missing">없음</div><figcaption>{html.escape(caption)}</figcaption></figure>'


def _run_names(*folders: Path) -> set[str]:
    return {p.name for folder in folders if folder.is_dir() for p in folder.iterdir()
            if p.is_dir() and _RUN.match(p.name)}


def write_compare(root: Path = ROOT, old_labeled: Path = OLD_LABELED, old_defs: Path = OLD_DEFS,
                  photos_root: Path = PHOTOS_ROOT, final_root: Path | None = None) -> Path:
    """root/index.html을 쓰고 그 경로를 돌려준다. final_root를 안 주면 root/final이다."""
    root, old_labeled, old_defs, photos_root = Path(root), Path(old_labeled), Path(old_defs), Path(photos_root)
    new_root = root / "new"
    final_root = Path(final_root) if final_root is not None else root / "final"
    runs = sorted(_run_names(old_labeled, old_defs, new_root, final_root),
                  key=lambda run: (_shoe_of(run), int(_RUN.match(run).group(2))))
    shoes: dict[str, list[str]] = {}
    for run in runs:
        shoes.setdefault(_shoe_of(run), []).append(run)

    sections = []
    for shoe, shoe_runs in shoes.items():
        rows = []
        for run in shoe_runs:
            old = (old_defs if shoe.startswith("defs-") else old_labeled) / run
            rows.append(
                f"<h3>{html.escape(run)}</h3><div class=\"run\">"
                + _cell(root, old / CLEANED, f"{run} 이전 프롬프트 (정리 후)")
                + _cell(root, new_root / run / CLEANED, f"{run} 왼쪽 신발 프롬프트 (정리 후)")
                + _cell(root, final_root / run / CLEANED, f"{run} 최종 프롬프트 (정리 후)")
                + "</div>")
        sections.append(f"<section><h2>{html.escape(shoe)}</h2>{_photos(root, photos_root, shoe)}"
                        f"{''.join(rows)}</section>\n")

    page = (
        '<!doctype html>\n<html lang="ko"><head><meta charset="utf-8">'
        f"<title>이전 프롬프트 / 왼쪽 신발 프롬프트 / 최종 프롬프트</title>\n<style>{_STYLE}</style></head><body>\n"
        "<h1>이전 프롬프트 / 왼쪽 신발 프롬프트 / 최종 프롬프트</h1>\n"
        "<p>회차마다 왼쪽부터 이전 프롬프트(이번 수정 전 운영 프롬프트), 왼쪽 신발 프롬프트(입력 사진 네 장이 같은 "
        "왼쪽 신발이라는 전제만 넣은 것), 최종 프롬프트(발등 연결·끈 제외 문장까지 넣은 것)입니다. "
        "모두 배경 정리를 거친 이미지입니다. 이미지를 누르면 크게 볼 수 있습니다 (휠·+/- 확대 축소, 끌어서 이동, Esc로 닫기).</p>\n"
        + "".join(sections) + _OVERLAY + f"<script>{_ZOOM_SCRIPT}</script>\n</body></html>\n"
    )
    out = root / "index.html"
    root.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="이전/왼쪽 신발/최종 프롬프트 비교 페이지를 만듭니다.")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--old-labeled", default=str(OLD_LABELED))
    parser.add_argument("--old-defs", default=str(OLD_DEFS))
    parser.add_argument("--final", default=str(FINAL))
    parser.add_argument("--photos", default=str(PHOTOS_ROOT))
    args = parser.parse_args(argv)
    print(write_compare(Path(args.root), Path(args.old_labeled), Path(args.old_defs), Path(args.photos),
                        Path(args.final)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
