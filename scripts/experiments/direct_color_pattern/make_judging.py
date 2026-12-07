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
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from scripts.experiments.direct_color_pattern.run_experiment import (  # noqa: E402
    CONDITIONS, CONTROL, HEEL_TOE_CONDITIONS, HEEL_TOE_DIR, OUT_DIR, RUNS, SHOES,
    TEMPLATE_DIR, TEMPLATE_RUNS, TEMPLATE_SHOES, TEMPLATE_TOP_CONDITIONS, TOE_LABEL_CONDITIONS, TOE_LABEL_DIR,
    V2_CONDITIONS, V2_DIR,
)

FEATURES_FILE = Path(__file__).parent / "features.json"
FEATURE_CHOICES = ("제자리", "바뀜", "양쪽 복제", "사라짐")
HEEL_CHOICES = ("반쪽 두 개", "통째 중복", "틈 닫힘")
ACCURACY_CHOICES = ("나쁨", "보통", "좋음")


@dataclass(frozen=True)
class Layout:
    """실험마다 다른 판정 화면 구성. 판정 항목과 집계 열이 이것으로 정해진다."""

    out_dir: Path
    conditions: tuple[str, ...]
    heel_choices: tuple[str, ...]
    toe_choices: tuple[str, ...] = ()   # 비어 있으면 앞코 절개 항목이 없다
    zones: tuple[str, ...] = ()         # 구역별 맞음/틀림 항목 (실험 3)
    shoes: tuple[str, ...] = SHOES
    runs: int = RUNS
    use_features: bool = True           # features.json의 신발별 특징 항목을 넣는가
    pick_best: bool = False             # 신발마다 "가장 나은 한 장"을 고르는가
    count_passes: bool = False          # 집계에 실험 4의 장별 합격(R60) 열을 넣는가


# 실험 3 (R49)
ZONES = (
    "끈구멍 줄(lace cage) 모양이 실물과 같다",
    "발등(vamp)이 한 장으로 이어진다",
    "앞코 절개가 토캡 안에서 끝난다",
    "목(throat) 자리를 원단으로 메우지 않았다",
    "위에서 내려다본 신발 그림이 아니라 평면 패턴이다",
    "배경이 흰색이다",
)
ZONE_CHOICES = ("맞음", "틀림")
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"

# 실험 4 (R59)
V2_TOE_CHOICES = ("토캡 안에서 갈라짐", "토캡이 갈라지지 않음", "vamp까지 갈라짐", "아일릿 스테이(Eyestay)까지 갈라짐")
V2_ZONES = (
    "vamp가 한 장으로 이어진다",
    "lace cage 모양이 실물과 같다",
    "발목 입구~아일릿 스테이 사이를 원단으로 메우지 않았다",
    "tongue를 그리지 않았다",
    "신발끈을 그리지 않았다",
    "실물에 없는 패널·모양이 없다",
    "틀의 선·글자가 남지 않았다",
    "좌우 배치가 맞다",
    "평면 패턴이다",
    "배경이 흰색이다",
)
TEMPLATE_HEEL_CHOICES = ("절반씩 나뉨", "양쪽에 온전히 중복", "가운데가 양쪽 다 빠짐", "틈이 닫히거나 이어짐", "틀을 벗어남")
# 보정(R50): 실험 2의 뒤축 판정을 실험 3 선택지 이름으로 옮긴다.
HEEL_TOE_TO_TEMPLATE_HEEL = {
    "로고·무늬가 절반씩 나뉨": "절반씩 나뉨",
    "양쪽에 온전히 중복": "양쪽에 온전히 중복",
    "틈이 닫히거나 이어짐": "틈이 닫히거나 이어짐",
    "뒤축 모양이 틀을 벗어남": "틀을 벗어남",
}
CALIBRATION = "calibration"   # key.json에서만 보이는 보정 이미지의 조건 값

LAYOUTS = {
    "direct": Layout(OUT_DIR, CONDITIONS, HEEL_CHOICES),
    # 2026-12-01 후속 실험 (R41)
    "heel_toe": Layout(
        HEEL_TOE_DIR,
        (CONTROL, *HEEL_TOE_CONDITIONS),
        ("로고·무늬가 절반씩 나뉨", "양쪽에 온전히 중복", "틈이 닫히거나 이어짐", "뒤축 모양이 틀을 벗어남"),
        ("V자 틈에서 멈춤", "vamp까지 이어짐", "lace cage까지 이어짐"),
    ),
    # 실험 3 (R49): 신발별 특징 대신 구역 형상, 신발마다 가장 나은 한 장
    "template_top": Layout(
        TEMPLATE_DIR, TEMPLATE_TOP_CONDITIONS, TEMPLATE_HEEL_CHOICES, zones=ZONES,
        shoes=TEMPLATE_SHOES, runs=TEMPLATE_RUNS, use_features=False, pick_best=True,
    ),
    # 실험 4 (R59): 앞코는 택일 항목, 맞음/틀림 구역 10개
    "v2_template": Layout(
        V2_DIR, V2_CONDITIONS, TEMPLATE_HEEL_CHOICES, toe_choices=V2_TOE_CHOICES, zones=V2_ZONES,
        shoes=TEMPLATE_SHOES, runs=2, use_features=False, pick_best=True, count_passes=True,
    ),
    # 실험 5 (R67): 판정 항목은 실험 4와 같다
    "toe_label": Layout(
        TOE_LABEL_DIR, TOE_LABEL_CONDITIONS, TEMPLATE_HEEL_CHOICES, toe_choices=V2_TOE_CHOICES, zones=V2_ZONES,
        shoes=TEMPLATE_SHOES, runs=2, use_features=False, pick_best=True, count_passes=True,
    ),
}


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
    const zones = {};
    ZONES.forEach((z, i) => { zones[z] = pick(`${id}__z${i}`); });
    judgments[id] = {
      features,
      zones: ZONES.length ? zones : undefined,
      heel: pick(`${id}__heel`),
      toe_cut: HAS_TOE ? pick(`${id}__toe`) : undefined,
      pattern_accuracy: pick(`${id}__accuracy`),
      reason: reason || null,
    };
  });
  const best = HAS_BEST ? pick("best") : undefined;
  const blob = new Blob([JSON.stringify({ shoe: SHOE, best, judgments }, null, 2)],
                        { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `judgments_${SHOE}.json`;
  a.click();
});
"""


def _page(shoe: str, features: list[str], cards: list[str], has_toe: bool = False,
          zones: tuple[str, ...] = (), has_best: bool = False) -> str:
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
        f"const HAS_TOE = {'true' if has_toe else 'false'};\n"
        f"const ZONES = {json.dumps(list(zones), ensure_ascii=False)};\n"
        f"const HAS_BEST = {'true' if has_best else 'false'};\n"
        f"{_SAVE_SCRIPT}{_ZOOM_SCRIPT}</script>\n</body></html>\n"
    )


def _card(image_id: str, features: list[str], layout: Layout = LAYOUTS["direct"]) -> str:
    rows = [
        f"<fieldset><legend>{html.escape(f)}</legend>{_radios(f'{image_id}__f{i}', FEATURE_CHOICES)}</fieldset>"
        for i, f in enumerate(features)
    ]
    rows += [
        f"<fieldset><legend>{CIRCLED[i]} {html.escape(z)}</legend>"
        f"{_radios(f'{image_id}__z{i}', ZONE_CHOICES)}</fieldset>"
        for i, z in enumerate(layout.zones)
    ]
    rows.append(f"<fieldset><legend>뒤축</legend>{_radios(f'{image_id}__heel', layout.heel_choices)}</fieldset>")
    if layout.toe_choices:
        rows.append(f"<fieldset><legend>앞코 절개</legend>"
                    f"{_radios(f'{image_id}__toe', layout.toe_choices)}</fieldset>")
    rows.append(
        f"<fieldset><legend>패턴 정확도</legend>"
        f"{_radios(f'{image_id}__accuracy', ACCURACY_CHOICES)}</fieldset>"
    )
    rows.append(
        f"<fieldset><legend>평가 이유</legend>"
        f'<textarea name="{image_id}__reason" aria-label="평가 이유"></textarea></fieldset>'
    )
    if layout.pick_best:
        rows.append(
            f"<fieldset><legend>가장 나은 한 장</legend><label>"
            f'<input type="radio" name="best" value="{image_id}"> 이 장을 고른다</label></fieldset>'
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
    layout: Layout = LAYOUTS["direct"],
    calibration: list[dict] | None = None,
) -> tuple[list[Path], Path]:
    """신발별 HTML 경로 목록과 key.json 경로를 돌려준다.

    calibration(pick_calibration의 결과)은 같은 신발 페이지에 새 ID로 섞는다. 보정 표시와
    이전 판정은 key.json에만 남는다(R50).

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
    def new_id() -> str:
        image_id = f"{rng.getrandbits(32):08x}"
        while image_id in key:
            image_id = f"{rng.getrandbits(32):08x}"
        return image_id

    for shoe in features:
        entries = []
        for condition in layout.conditions:
            for n in range(1, layout.runs + 1):
                image = Path(results_dir) / condition / shoe / f"run_{n}.png"
                if not image.exists():
                    continue
                image_id = new_id()
                key[image_id] = {"condition": condition, "shoe": shoe, "run": n}
                entries.append((image_id, image))
        for item in calibration or []:
            if item["shoe"] != shoe:
                continue
            image_id = new_id()
            source = {k: v for k, v in item.items() if k not in ("image", "shoe")}
            key[image_id] = {"condition": CALIBRATION, "shoe": shoe, "run": None, "calibration": source}
            entries.append((image_id, item["image"]))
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
        cards = [_card(image_id, shoe_features, layout) for image_id, _ in found[shoe]]
        page.write_text(_page(shoe, shoe_features, cards, bool(layout.toe_choices),
                              layout.zones, layout.pick_best), encoding="utf-8")
        pages.append(page)

    key_path.write_text(json.dumps(key, ensure_ascii=False, indent=2), encoding="utf-8")
    return pages, key_path


def pick_calibration(
    source_dir: Path,
    shoes,
    count: int = 10,
    seed: int | None = None,
    conditions: tuple[str, ...] = (CONTROL, *HEEL_TOE_CONDITIONS),
    require: tuple[str, ...] = ("pattern_accuracy", "heel"),
) -> list[dict]:
    """앞 실험에서 판정한 이미지 count장을 신발과 조건이 고르게 섞이도록 고른다 (R50, R59).

    require의 항목을 모두 판정한 장만 후보다. 신발마다 같은 수(나머지는 앞 신발부터)를,
    조건은 돌아가며 고르고 한 신발 안에서는 조건이 겹치지 않게 한다. 실험 2의 뒤축 판정은
    실험 3 선택지 이름으로 옮겨 둔다. 기본값은 실험 3이 실험 2에서 고를 때의 설정이다.
    """
    source_dir = Path(source_dir)
    key = json.loads((source_dir / "judging" / "key.json").read_text(encoding="utf-8"))
    judged: dict[str, dict] = {}
    for path in sorted((source_dir / "judging").glob("judgments_*.json")):
        judged.update(json.loads(path.read_text(encoding="utf-8"))["judgments"])

    candidates: dict[tuple[str, str], list[str]] = {}
    for image_id, entry in sorted(key.items()):
        answer = judged.get(image_id) or {}
        if entry["condition"] in conditions and all(answer.get(item) for item in require):
            candidates.setdefault((entry["shoe"], entry["condition"]), []).append(image_id)

    shoes = [shoe for shoe in shoes if any(s == shoe for s, _ in candidates)]
    rng = random.Random(seed)
    picked, turn = [], 0
    for i, shoe in enumerate(shoes):
        quota = count // len(shoes) + (1 if i < count % len(shoes) else 0)
        used: set[str] = set()
        for _ in range(quota):
            order = [conditions[(turn + k) % len(conditions)] for k in range(len(conditions))]
            choice = next((c for c in order if c not in used and candidates.get((shoe, c))), None)
            choice = choice or next((c for c in order if candidates.get((shoe, c))), None)
            turn += 1
            if choice is None:
                continue
            image_id = rng.choice(candidates[(shoe, choice)])
            candidates[(shoe, choice)].remove(image_id)
            used.add(choice)
            entry, answer = key[image_id], judged[image_id]
            picked.append({
                "shoe": shoe, "condition": choice, "run": entry["run"], "id": image_id,
                "pattern_accuracy": answer["pattern_accuracy"],
                "heel": HEEL_TOE_TO_TEMPLATE_HEEL.get(answer.get("heel"), answer.get("heel")),
                "image": source_dir / choice / shoe / f"run_{entry['run']}.png",
            })
    return picked


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="신발별 판정 화면을 만듭니다.")
    parser.add_argument("--force", action="store_true",
                        help="이미 있는 대응표(key.json)를 새 ID로 덮어씁니다")
    parser.add_argument("--experiment", choices=sorted(LAYOUTS), default="direct",
                        help="direct: 2026-11-30 실험, heel_toe: 2026-12-01 후속 실험, template_top: 실험 3, v2_template: 실험 4, toe_label: 실험 5")
    args = parser.parse_args(argv)
    layout = LAYOUTS[args.experiment]
    features = load_features() if layout.use_features else {shoe: [] for shoe in layout.shoes}
    calibration = None
    if args.experiment == "v2_template":
        # 실험 3 판정에서 고른다. 항목이 달라 패턴 정확도만 비교한다.
        calibration = pick_calibration(TEMPLATE_DIR, TEMPLATE_SHOES, count=10,
                                       conditions=TEMPLATE_TOP_CONDITIONS, require=("pattern_accuracy",))
    if args.experiment == "toe_label":
        # 실험 4 판정에서 고른다(R67). 패턴 정확도만 비교한다.
        calibration = pick_calibration(V2_DIR, TEMPLATE_SHOES, count=10,
                                       conditions=V2_CONDITIONS, require=("pattern_accuracy",))
    if args.experiment == "template_top":
        calibration = pick_calibration(HEEL_TOE_DIR, SHOES, count=10)
        # 보정 장을 고르는 무작위성은 고정하지 않는다. 고른 결과는 key.json에 남는다.
    pages, key_path = build(features, layout.out_dir, layout.out_dir / "judging",
                            force=args.force, layout=layout, calibration=calibration)
    for page in pages:
        print(page)
    print(f"대응표(판정 전에 열지 마세요): {key_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
