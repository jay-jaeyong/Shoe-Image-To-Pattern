"""신발별 판정 화면(HTML)을 만든다. 채점은 사람만 한다.

신발마다 조건 3개 × 4회 = 12장을 무작위 ID로 섞어 한 장의 HTML에 보여준다.
이미지는 ID 이름으로 복사해 HTML 옆에 두고, ID와 조건의 대응은 HTML 폴더
밖의 key.json에만 쓴다. HTML에는 조건 이름이 나오지 않는다.

각 장마다 신발별 특징(features.json)은 제자리/바뀜/양쪽 복제/사라짐 중 하나,
뒤축은 반쪽 두 개/통째 중복/틈 닫힘 중 하나, 패턴 정확도는 나쁨/보통/좋음 중
하나를 고르고 평가 이유를 적는다. 이미지를 누르면 전체 창에서 확대해 볼 수 있다.
"저장"을 누르면 판정 JSON(judgments_<신발>.json)을 내려받는다.

    uv run python scripts/experiments/direct_color_pattern/make_judging.py
"""

from __future__ import annotations

import argparse
import html
import json
import random
import shutil
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from scripts.experiments.direct_color_pattern.run_experiment import (  # noqa: E402
    CONDITIONS, OUT_DIR, RUNS,
)

FEATURES_FILE = Path(__file__).parent / "features.json"
FEATURE_CHOICES = ("제자리", "바뀜", "양쪽 복제", "사라짐")
HEEL_CHOICES = ("반쪽 두 개", "통째 중복", "틈 닫힘")
ACCURACY_CHOICES = ("나쁨", "보통", "좋음")


def load_features(path: Path = FEATURES_FILE) -> dict[str, list[str]]:
    """{신발 폴더 이름: [특징, ...]} 형식의 JSON을 읽는다."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _radios(name: str, choices) -> str:
    return " ".join(
        f'<label><input type="radio" name="{html.escape(name)}" value="{html.escape(c)}"> '
        f"{html.escape(c)}</label>"
        for c in choices
    )


_STYLE = """
body { font-family: sans-serif; margin: 24px; }
.card { display: flex; gap: 24px; border-top: 1px solid #ccc; padding: 16px 0; }
.card img { width: 420px; border: 1px solid #ddd; cursor: zoom-in; }
fieldset { margin: 0 0 8px; }
textarea { width: 420px; height: 72px; }
#zoom { position: fixed; inset: 0; background: rgba(20, 20, 20, 0.92); display: none;
        overflow: hidden; z-index: 10; }
#zoom.open { display: block; }
#zoom-img { position: absolute; left: 0; top: 0; transform-origin: 0 0; cursor: grab;
            user-select: none; -webkit-user-drag: none; max-width: none; }
#zoom-img.dragging { cursor: grabbing; }
#zoom-bar { position: fixed; top: 12px; right: 12px; display: flex; gap: 6px; z-index: 11; }
#zoom-bar button { font-size: 18px; min-width: 40px; padding: 4px 10px; }
"""

# 확대: 카드 이미지를 누르면 전체 창 오버레이가 열린다. 휠(또는 +/-)은 커서(버튼이면
# 화면 가운데)를 중심으로 확대·축소하고, 끌면 이동한다. Esc나 닫기 버튼으로 돌아간다.
_ZOOM_SCRIPT = """
(() => {
  const overlay = document.getElementById("zoom");
  const img = document.getElementById("zoom-img");
  let scale = 1, x = 0, y = 0, drag = null;
  const apply = () => { img.style.transform = `translate(${x}px, ${y}px) scale(${scale})`; };
  const fit = () => {
    const s = Math.min(innerWidth / img.naturalWidth, innerHeight / img.naturalHeight);
    scale = s; x = (innerWidth - img.naturalWidth * s) / 2; y = (innerHeight - img.naturalHeight * s) / 2;
    apply();
  };
  const zoomAt = (factor, cx, cy) => {
    const next = Math.min(40, Math.max(0.05, scale * factor));
    x = cx - (cx - x) * (next / scale); y = cy - (cy - y) * (next / scale);
    scale = next; apply();
  };
  const open = (src) => {
    img.onload = fit; img.src = src; overlay.classList.add("open");
    if (img.complete && img.naturalWidth) fit();
  };
  const close = () => { overlay.classList.remove("open"); drag = null; };
  document.querySelectorAll(".card img").forEach((el) => {
    el.addEventListener("click", () => open(el.getAttribute("src")));
  });
  overlay.addEventListener("wheel", (e) => {
    e.preventDefault();
    zoomAt(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX, e.clientY);
  }, { passive: false });
  img.addEventListener("pointerdown", (e) => {
    drag = { px: e.clientX, py: e.clientY, x, y };
    img.setPointerCapture(e.pointerId); img.classList.add("dragging");
  });
  img.addEventListener("pointermove", (e) => {
    if (!drag) return;
    x = drag.x + e.clientX - drag.px; y = drag.y + e.clientY - drag.py; apply();
  });
  const stop = () => { drag = null; img.classList.remove("dragging"); };
  img.addEventListener("pointerup", stop);
  img.addEventListener("pointercancel", stop);
  document.getElementById("zoom-in").addEventListener("click", () => zoomAt(1.25, innerWidth / 2, innerHeight / 2));
  document.getElementById("zoom-out").addEventListener("click", () => zoomAt(1 / 1.25, innerWidth / 2, innerHeight / 2));
  document.getElementById("zoom-fit").addEventListener("click", fit);
  document.getElementById("zoom-close").addEventListener("click", close);
  document.addEventListener("keydown", (e) => {
    if (!overlay.classList.contains("open")) return;
    if (e.key === "Escape") close();
    else if (e.key === "+" || e.key === "=") zoomAt(1.25, innerWidth / 2, innerHeight / 2);
    else if (e.key === "-") zoomAt(1 / 1.25, innerWidth / 2, innerHeight / 2);
  });
})();
"""

_SAVE_SCRIPT = """
document.getElementById("save").addEventListener("click", () => {
  const pick = (name) => {
    const el = document.querySelector(`input[name="${CSS.escape(name)}"]:checked`);
    return el ? el.value : null;
  };
  const judgments = {};
  document.querySelectorAll(".card").forEach((card) => {
    const id = card.dataset.id;
    const features = {};
    FEATURES.forEach((f, i) => { features[f] = pick(`${id}__f${i}`); });
    const reason = card.querySelector(`textarea[name="${CSS.escape(id + "__reason")}"]`).value.trim();
    judgments[id] = {
      features,
      heel: pick(`${id}__heel`),
      pattern_accuracy: pick(`${id}__accuracy`),
      reason: reason || null,
    };
  });
  const blob = new Blob([JSON.stringify({ shoe: SHOE, judgments }, null, 2)],
                        { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `judgments_${SHOE}.json`;
  a.click();
});
"""


def _page(shoe: str, features: list[str], cards: list[str]) -> str:
    return (
        '<!doctype html>\n<html lang="ko"><head><meta charset="utf-8">'
        f"<title>판정 — {html.escape(shoe)}</title>\n<style>{_STYLE}</style></head><body>\n"
        f"<h1>{html.escape(shoe)}</h1>\n"
        "<p>각 장마다 특징, 뒤축, 패턴 정확도를 하나씩 고르고 평가 이유를 적은 뒤 맨 아래 "
        "\"저장\"을 누르세요. 이미지를 누르면 크게 볼 수 있습니다 "
        "(휠·+/- 확대 축소, 끌어서 이동, Esc로 닫기).</p>\n"
        + "".join(cards)
        + '<button id="save">저장</button>\n'
        '<div id="zoom" role="dialog" aria-label="이미지 확대">'
        '<div id="zoom-bar">'
        '<button id="zoom-in" type="button" aria-label="확대">+</button>'
        '<button id="zoom-out" type="button" aria-label="축소">−</button>'
        '<button id="zoom-fit" type="button">맞춤</button>'
        '<button id="zoom-close" type="button" aria-label="닫기">닫기 ✕</button>'
        '</div><img id="zoom-img" alt="확대 이미지" draggable="false"></div>\n'
        "<script>\n"
        f"const SHOE = {json.dumps(shoe, ensure_ascii=False)};\n"
        f"const FEATURES = {json.dumps(features, ensure_ascii=False)};\n"
        f"{_SAVE_SCRIPT}{_ZOOM_SCRIPT}</script>\n</body></html>\n"
    )


def _card(image_id: str, features: list[str]) -> str:
    rows = [
        f"<fieldset><legend>{html.escape(f)}</legend>{_radios(f'{image_id}__f{i}', FEATURE_CHOICES)}</fieldset>"
        for i, f in enumerate(features)
    ]
    rows.append(f"<fieldset><legend>뒤축</legend>{_radios(f'{image_id}__heel', HEEL_CHOICES)}</fieldset>")
    rows.append(
        f"<fieldset><legend>패턴 정확도</legend>"
        f"{_radios(f'{image_id}__accuracy', ACCURACY_CHOICES)}</fieldset>"
    )
    rows.append(
        f"<fieldset><legend>평가 이유</legend>"
        f'<textarea name="{image_id}__reason" aria-label="평가 이유"></textarea></fieldset>'
    )
    return (
        f'<div class="card" data-id="{image_id}">'
        f'<div><img src="{image_id}.png" alt="{image_id}"><p>{image_id}</p></div>'
        f'<div>{"".join(rows)}</div></div>\n'
    )


def _blind_copy(source: Path, target: Path, canvas: tuple[int, int]) -> None:
    """공통 캔버스 크기로 그대로 늘려 메타데이터 없이 저장한다.

    공급자마다 출력 크기가 달라서, 그대로 두면 크기만으로 조건이 드러난다. 여백을
    채우면 비율 차이가 테두리로 남으므로 정확히 캔버스 크기로 맞춘다(비율 왜곡 1% 미만).
    투명도는 흰 바탕에 합친 뒤 줄인다.
    """
    with Image.open(source) as im:
        rgba = im.convert("RGBA")
    flat = Image.new("RGB", rgba.size, (255, 255, 255))
    flat.paste(rgba, mask=rgba.getchannel("A"))
    if flat.size != canvas:
        flat = flat.resize(canvas, Image.LANCZOS)
    flat.save(target)


def build(
    features: dict[str, list[str]],
    results_dir: Path,
    out_dir: Path,
    seed: int | None = None,
    force: bool = False,
) -> tuple[list[Path], Path]:
    """신발별 HTML 경로 목록과 key.json 경로를 돌려준다.

    out_dir/pages/<신발>/index.html 과 <ID>.png, out_dir/key.json 을 만든다.
    key.json이 이미 있으면 그 ID로 받은 판정을 잃지 않도록 force=True일 때만 다시 만든다.
    """
    out_dir = Path(out_dir)
    key_path = out_dir / "key.json"
    if key_path.exists() and not force:
        raise FileExistsError(
            f"대응표가 이미 있습니다: {key_path}\n"
            f"다시 만들면 이미 받은 판정의 ID가 풀리지 않습니다. 정말 다시 만들려면 --force를 쓰세요."
        )

    rng = random.Random(seed)
    key: dict[str, dict] = {}
    found: dict[str, list[tuple[str, Path]]] = {}
    for shoe in features:
        entries = []
        for condition in CONDITIONS:
            for n in range(1, RUNS + 1):
                image = Path(results_dir) / condition / shoe / f"run_{n}.png"
                if not image.exists():
                    continue
                image_id = f"{rng.getrandbits(32):08x}"
                while image_id in key:
                    image_id = f"{rng.getrandbits(32):08x}"
                key[image_id] = {"condition": condition, "shoe": shoe, "run": n}
                entries.append((image_id, image))
        rng.shuffle(entries)
        found[shoe] = entries

    sizes = []
    for entries in found.values():
        for _, image in entries:
            with Image.open(image) as im:
                sizes.append(im.size)
    canvas = (max((w for w, _ in sizes), default=1), max((h for _, h in sizes), default=1))

    pages: list[Path] = []
    for shoe, shoe_features in features.items():
        page_dir = out_dir / "pages" / shoe
        shutil.rmtree(page_dir, ignore_errors=True)   # 다시 만들 때 옛 ID 이미지가 남지 않게
        page_dir.mkdir(parents=True)
        for image_id, image in found[shoe]:            # 섞인 순서대로 쓴다
            _blind_copy(image, page_dir / f"{image_id}.png", canvas)
        page = page_dir / "index.html"
        cards = [_card(image_id, shoe_features) for image_id, _ in found[shoe]]
        page.write_text(_page(shoe, shoe_features, cards), encoding="utf-8")
        pages.append(page)

    key_path.write_text(json.dumps(key, ensure_ascii=False, indent=2), encoding="utf-8")
    return pages, key_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="신발별 판정 화면을 만듭니다.")
    parser.add_argument("--force", action="store_true",
                        help="이미 있는 대응표(key.json)를 새 ID로 덮어씁니다")
    args = parser.parse_args(argv)
    pages, key_path = build(load_features(), OUT_DIR, OUT_DIR / "judging", force=args.force)
    for page in pages:
        print(page)
    print(f"대응표(판정 전에 열지 마세요): {key_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
