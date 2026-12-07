#!/usr/bin/env python3
"""틀 맞춤 프롬프트 수정 전후 결과를 한 장의 HTML로 비교합니다.

<outputs>/prompt_compare/fit_compare.html에 신발마다 한 구역을 만듭니다. 구역 맨 위에 입력 사진 네 장,
그 아래 "맞춤 수정 전 (최종 프롬프트)" 줄(prompt_compare/final)과 "맞춤 수정 후" 줄(prompt_compare/fit)에
실행별 결과를 놓고, 틀 외곽선을 CSS로 겹쳐 보입니다. 이미지는 prompt_compare/fit_assets/에 작은 JPEG으로
복사해 쓰므로 웹 루트를 outputs/로 두고 서빙해도 경로가 밖으로 나가지 않습니다.

    uv run python scripts/make_fit_compare.py [--outputs outputs] [--photos inputs/photos] [--guide ...]
"""

from __future__ import annotations

import argparse
import html
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image  # noqa: E402

from scripts.experiments.direct_color_pattern import measure_fit  # noqa: E402
from scripts.make_gallery import _OVERLAY, _STYLE, _ZOOM_SCRIPT  # noqa: E402
from services.color_pattern_direct import background_cleanup as bc  # noqa: E402

SHOES = ("asics_GEL_SONOMA", "defs-01", "defs-02", "defs-03", "asics_GEL-NYC", "defs-04",
         "nike_air_max_95_big_bubble")
VIEWS = ("lateral", "medial", "heel", "top")
EXTENSIONS = ("webp", "jpg", "jpeg", "png")
SIDES = (("final", "맞춤 수정 전 (최종 프롬프트)"), ("fit", "맞춤 수정 후"))
PHOTO_MAX, PHOTO_QUALITY, RESULT_WIDTH = 600, 85, 900
GUIDE = measure_fit.GUIDE

_EXTRA_STYLE = """
.run figure { width: 300px; max-width: 100%; }
.run figure img, .photos figure img { max-width: 100%; height: auto; }
.shot { position: relative; line-height: 0; }
.shot > img { width: 100%; }
.shot > img.outline { position: absolute; inset: 0; height: 100%; mix-blend-mode: multiply; pointer-events: none; }
body.no-outline .outline { display: none; }
.badge { background: #c00; color: #fff; border-radius: 3px; padding: 0 5px; margin-left: 4px; }
table { border-collapse: collapse; } td, th { border: 1px solid #aaa; padding: 3px 10px; text-align: center; }
#toggle { font-size: 16px; padding: 6px 12px; margin: 8px 0; }
"""

_TOGGLE_SCRIPT = """
document.getElementById("toggle").addEventListener("click", (e) => {
  const hidden = document.body.classList.toggle("no-outline");
  e.target.textContent = hidden ? "틀 외곽선 보이기" : "틀 외곽선 숨기기";
});
"""


def _jpeg(src: Path, dest: Path, width: int | None = None, max_side: int | None = None) -> None:
    image = bc._flatten(Image.open(src))
    if width:
        image = image.resize((width, round(image.height * width / image.width)), Image.LANCZOS)
    if max_side:
        image.thumbnail((max_side, max_side), Image.LANCZOS)
    image.save(dest, "JPEG", quality=PHOTO_QUALITY)


def _runs(root: Path, shoe: str) -> list[Path]:
    pattern = re.compile(rf"^{re.escape(shoe)}-(\d+)$")
    found = [(int(m[1]), p) for p in root.iterdir() if root.is_dir() and (m := pattern.match(p.name))
             and (p / measure_fit.CLEANED).is_file()]
    return [p for _, p in sorted(found)]


def _photo_figures(photos: Path, assets: Path, shoe: str) -> str:
    figures = []
    for view in VIEWS:
        src = next((photos / shoe / f"{view}.{e}" for e in EXTENSIONS if (photos / shoe / f"{view}.{e}").is_file()), None)
        if src is not None:
            name = f"photo_{shoe}_{view}.jpg"
            _jpeg(src, assets / name, max_side=PHOTO_MAX)
            figures.append(f'<figure class="card"><img src="fit_assets/{name}" alt="{view}" loading="lazy">'
                           f"<figcaption>{view}</figcaption></figure>")
    return f'<div class="photos">{"".join(figures) or "입력 사진을 찾지 못했습니다"}</div>'


def _run_figure(side: str, run: Path, assets: Path, silhouette: Image.Image, rel: str) -> tuple[str, bool | None]:
    full = run / measure_fit.CLEANED
    name = f"{side}_{run.name}.jpg"
    _jpeg(full, assets / name, width=RESULT_WIDTH)
    fit = measure_fit.measure(Image.open(full), silhouette)
    if fit is None:
        note, over = "패턴 없음", None
    else:
        badge = '<span class="badge">넘침</span>' if fit.overflowed else ""
        note, over = f"넘침 {fit.overflow:.1f}%{badge}", fit.overflowed
    caption = f'{html.escape(run.name)} · {note} · <a href="{html.escape(rel)}" target="_blank">원본 PNG</a>'
    return (f'<figure class="card"><div class="shot"><img src="fit_assets/{name}" alt="{html.escape(run.name)}" '
            f'loading="lazy"><img class="outline" src="fit_assets/guide.png" alt="" aria-hidden="true"></div>'
            f"<figcaption>{caption}</figcaption></figure>"), over


def write_page(outputs: Path, photos: Path, guide: Path, shoes: tuple[str, ...] = SHOES) -> tuple[Path, int]:
    """fit_compare.html과 fit_assets/를 쓰고 (HTML 경로, 결과 이미지 수)를 돌려준다."""
    base = Path(outputs) / "prompt_compare"
    assets = base / "fit_assets"
    assets.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(guide, assets / "guide.png")
    silhouette = bc.template_silhouette(Image.open(guide), measure_fit.SIZE)

    sections, rows, count = [], [], 0
    for shoe in shoes:
        parts, tally = [f"<h2>{html.escape(shoe)}</h2>", _photo_figures(Path(photos), assets, shoe)], []
        for side, label in SIDES:
            figures, overs = [], []
            for run in _runs(base / side, shoe):
                rel = (run / measure_fit.CLEANED).relative_to(base).as_posix()
                figure, over = _run_figure(side, run, assets, silhouette, rel)
                figures.append(figure)
                overs.append(over)
            count += len(figures)
            parts.append(f'<h3>{label}</h3><div class="run">{"".join(figures) or "결과 없음"}</div>')
            tally.append(f"{sum(bool(o) for o in overs)}/{len(overs)}")
        sections.append(f"<section>{''.join(parts)}</section>\n")
        rows.append(f"<tr><td>{html.escape(shoe)}</td><td>{tally[0]}</td><td>{tally[1]}</td></tr>")

    page = (
        '<!doctype html>\n<html lang="ko"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>틀 맞춤 프롬프트 수정 전후</title>\n<style>{_STYLE}{_EXTRA_STYLE}</style></head><body>\n"
        "<h1>틀 맞춤 프롬프트 수정 전후</h1>\n"
        "<p>무엇을 바꿨나: 프롬프트의 4순위·5순위·input[8]·fit_rule[7] 문장을 수정했습니다. "
        "판정 기준: 틀 밖에 나온 원단 넓이가 틀 면적의 10%를 넘으면 '넘침'입니다. "
        "이미지를 누르면 크게 볼 수 있습니다 (휠·+/- 확대 축소, 끌어서 이동, Esc로 닫기).</p>\n"
        '<button id="toggle" type="button">틀 외곽선 숨기기</button>\n'
        "<table><tr><th>신발</th><th>수정 전 넘침</th><th>수정 후 넘침</th></tr>"
        + "".join(rows) + "</table>\n" + "".join(sections) + _OVERLAY
        + f"<script>{_ZOOM_SCRIPT}{_TOGGLE_SCRIPT}</script>\n</body></html>\n"
    )
    out = base / "fit_compare.html"
    out.write_text(page, encoding="utf-8")
    return out, count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="틀 맞춤 프롬프트 수정 전후 비교 HTML을 만듭니다.")
    parser.add_argument("--outputs", default="outputs", type=Path)
    parser.add_argument("--photos", default="inputs/photos", type=Path)
    parser.add_argument("--guide", default=GUIDE, type=Path)
    args = parser.parse_args(argv)
    if not (args.outputs / "prompt_compare").is_dir():
        parser.error(f"비교 폴더가 없습니다: {args.outputs / 'prompt_compare'}")
    out, count = write_page(args.outputs, args.photos, args.guide)
    print(f"{out} (결과 이미지 {count}장)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
