"""배경 정리(R8)를 기존 실험 출력으로 확인한다 (R11). API를 부르지 않는다.

outputs/experiments/v2_template/ 32장과 outputs/experiments/toe_label/ 30장에 운영 서비스와 같은
clean_background를 적용해(틀은 그 조건에서 실제로 보낸 것), 장별로 장별로 사용자 판정("틀의 선·글자가 남지 않았다"), 지운 덩어리 수·면적,
지운 자리(가까운 덩어리끼리 묶은 상자)를 표로 출력한다.

덩어리를 지웠거나 판정이 틀림인 장은 정리 전후 비교 이미지를 만든다(왼쪽: 정리 전, 지운 자리를
빨간 상자로 표시 | 오른쪽: 정리 후). 위치는 outputs/experiments/cleanup_validation/<실험>/<조건>/
<신발>/run_<n>.png이다. 사용자가 이 이미지를 눈으로 확인한다.

    uv run python scripts/experiments/direct_color_pattern/validate_cleanup.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from scripts.experiments.direct_color_pattern import run_experiment  # noqa: E402
from scripts.experiments.direct_color_pattern.aggregate import load_exports  # noqa: E402
from services.color_pattern_direct.background_cleanup import clean_background  # noqa: E402


@dataclass(frozen=True)
class Corpus:
    """검증할 실험 출력. 조건·신발·회차 안의 run_<n>.png만 세고, count장이어야 한다."""
    directory: Path
    conditions: tuple[str, ...]
    shoes: tuple[str, ...]
    runs: int
    count: int


# 검증 대상과 장 수 (R11). 하나라도 다르면 표를 만들지 않고 멈춘다.
CORPORA = (
    Corpus(*run_experiment.EXPERIMENTS["v2_template"], count=32),
    Corpus(*run_experiment.EXPERIMENTS["toe_label"], count=30),
)
# 조건마다 생성할 때 보낸 틀
GUIDES = {**run_experiment.V2_GUIDES, **run_experiment.TOE_LABEL_GUIDES}
OUT_DIR = Path("outputs/experiments/cleanup_validation")
RESIDUE_ZONE = "틀의 선·글자가 남지 않았다"
GROUP_GAP = 40   # 이 거리 안의 덩어리는 한 자리로 묶어 표에 적는다
PAD = 6          # 비교 이미지의 빨간 상자 여유


def residue_verdicts(experiment_dir: Path) -> dict[tuple[str, str, int], str]:
    """(조건, 신발, 회차) → 사용자 판정. 판정 파일이 없으면 빈 사전."""
    judging = Path(experiment_dir) / "judging"
    key_path = judging / "key.json"
    exports = sorted(judging.glob("judgments_*.json"))
    if not exports:
        return {}
    if not key_path.exists():
        raise FileNotFoundError(f"판정 파일은 있는데 가린 ID를 되돌릴 key.json이 없습니다: {key_path}")
    key = json.loads(key_path.read_text(encoding="utf-8"))
    verdicts = {}
    # 같은 이미지 ID가 두 판정 파일에 있으면 load_exports가 ValueError로 거부한다.
    for doc in load_exports(exports):
        for blind_id, judgment in doc["judgments"].items():
            entry = key[blind_id]
            if entry["condition"] == "calibration":
                continue
            verdict = (judgment.get("zones") or {}).get(RESIDUE_ZONE)
            if verdict is not None:
                verdicts[(entry["condition"], entry["shoe"], entry["run"])] = verdict
    return verdicts


Identity = tuple[str, str, int]   # (조건, 신발, 회차)


def images(corpus: Corpus) -> dict[Identity, Path]:
    """조건·신발·회차 안에 있는 정식 이름(run_<n>.png) 파일만."""
    found = {}
    for condition in corpus.conditions:
        for shoe in corpus.shoes:
            for n in range(1, corpus.runs + 1):
                path = Path(corpus.directory) / condition / shoe / f"run_{n}.png"
                if path.is_file():
                    found[(condition, shoe, n)] = path
    return found


def _last_rows(corpus: Corpus) -> dict[Identity, dict]:
    """runs.jsonl에서 회차마다 마지막 기록 (조건·신발·회차 범위 안만)."""
    log = Path(corpus.directory) / "runs.jsonl"
    last = {}
    if log.exists():
        for line in log.read_text(encoding="utf-8").splitlines():
            if line:
                row = json.loads(line)
                key = (row["condition"], row["shoe"], row["run"])
                if key[0] in corpus.conditions and key[1] in corpus.shoes and 1 <= key[2] <= corpus.runs:
                    last[key] = row
    return last


def successful_runs(corpus: Corpus) -> set[Identity]:
    """runs.jsonl에서 마지막 기록이 "ok"인 회차."""
    return {key for key, row in _last_rows(corpus).items() if row.get("status") == "ok"}


def guide_problems(corpora, guides: dict[str, Path]) -> list[str]:
    """성공 회차에 기록된 틀 해시(input_hashes.guide)가 검증에 쓸 틀 파일과 다르면 그 내용을 적은 문장."""
    problems = []
    digests: dict[str, str] = {}
    for corpus in corpora:
        mismatched: dict[str, list[Identity]] = {}
        for key, row in sorted(_last_rows(corpus).items()):
            if row.get("status") != "ok":
                continue
            condition = key[0]
            if condition not in digests:
                digests[condition] = hashlib.sha256(Path(guides[condition]).read_bytes()).hexdigest()
            if (row.get("input_hashes") or {}).get("guide") != digests[condition]:
                mismatched.setdefault(condition, []).append(key)
        for condition, keys in mismatched.items():
            problems.append(f"{corpus.directory}: {condition}의 틀 {guides[condition]}이 생성 때 기록된 틀과 다릅니다 "
                            f"({_names(keys)})")
    return problems


def _names(identities) -> str:
    return ", ".join(f"{c}/{s}/run {n}" for c, s, n in sorted(identities))


def corpus_problems(corpora) -> list[str]:
    """장 수가 기대와 다르거나, 있는 파일이 runs.jsonl의 성공 회차와 다르면 그 내용을 적은 문장."""
    problems = []
    for corpus in corpora:
        found = set(images(corpus))
        if len(found) != corpus.count:
            problems.append(f"{corpus.directory}: 기대 {corpus.count}장, 실제 {len(found)}장")
        expected = successful_runs(corpus)
        if found != expected:
            parts = []
            if expected - found:
                parts.append(f"성공 기록은 있는데 파일이 없음: {_names(expected - found)}")
            if found - expected:
                parts.append(f"파일은 있는데 성공 기록이 없음: {_names(found - expected)}")
            problems.append(f"{corpus.directory}: " + "; ".join(parts))
    return problems


def group_boxes(boxes: list[tuple[int, int, int, int]], gap: int = GROUP_GAP) -> list[tuple[int, int, int, int]]:
    """gap 안에서 겹치는 상자끼리 합친다. 더 합칠 것이 없을 때까지 반복한다."""
    groups = [tuple(box) for box in boxes]
    merged = True
    while merged:
        merged = False
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                a, b = groups[i], groups[j]
                if a[0] - gap <= b[2] and b[0] - gap <= a[2] and a[1] - gap <= b[3] and b[1] - gap <= a[3]:
                    groups[i] = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
                    del groups[j]
                    merged = True
                    break
            if merged:
                break
    return sorted(groups, key=lambda box: (box[1], box[0]))


def comparison(before: Image.Image, after: Image.Image, boxes) -> Image.Image:
    marked = before.convert("RGB").copy()
    draw = ImageDraw.Draw(marked)
    for x0, y0, x1, y1 in boxes:
        draw.rectangle((x0 - PAD, y0 - PAD, x1 + PAD, y1 + PAD), outline=(255, 0, 0), width=3)
    gap = 24
    sheet = Image.new("RGB", (before.width * 2 + gap, before.height), (255, 255, 255))
    sheet.paste(marked, (0, 0))
    sheet.paste(after, (before.width + gap, 0))
    ImageDraw.Draw(sheet).line([(before.width + gap // 2, 0), (before.width + gap // 2, before.height)],
                               fill=(255, 0, 0), width=2)
    return sheet.resize((sheet.width // 2, sheet.height // 2), Image.LANCZOS)


def validate(corpora=CORPORA, out_dir: Path = OUT_DIR, guides=None) -> list[dict]:
    """장별 결과 행 목록. 비교 이미지는 out_dir에 쓴다. guides는 조건 → 그 조건에서 보낸 틀."""
    guides = GUIDES if guides is None else guides
    frames: dict[str, Image.Image] = {}
    rows = []
    for corpus in corpora:
        experiment_dir = Path(corpus.directory)
        verdicts = residue_verdicts(experiment_dir)
        for (condition, shoe, run), path in sorted(images(corpus).items()):
            if condition not in frames:
                frames[condition] = Image.open(guides[condition]).convert("RGB")
            before = Image.open(path).convert("RGB")
            result = clean_background(before, frames[condition])
            groups = group_boxes([blob["bbox"] for blob in result.removed])
            verdict = verdicts.get((condition, shoe, run), "미판정")
            compare_path = None
            if result.removed or verdict == "틀림":
                compare_path = Path(out_dir) / experiment_dir.name / condition / shoe / path.name
                compare_path.parent.mkdir(parents=True, exist_ok=True)
                comparison(before, result.cleaned, groups).save(compare_path)
            rows.append({
                "experiment": experiment_dir.name, "condition": condition, "shoe": shoe, "run": run,
                "verdict": verdict, "removed": len(result.removed),
                "area": sum(blob["area"] for blob in result.removed), "groups": groups,
                "compare": compare_path,
            })
    return rows


def table(rows: list[dict]) -> str:
    lines = ["| 실험 | 조건 | 신발 | 회차 | 틀 잔류 판정 | 지운 덩어리 | 지운 면적(px) | 지운 자리(x0, y0, x1, y1) | 비교 이미지 |",
             "|---|---|---|---|---|---|---|---|---|"]
    for row in rows:
        verdict = "틀림(잔류)" if row["verdict"] == "틀림" else row["verdict"]
        places = "<br>".join(str(box) for box in row["groups"]) or "-"
        lines.append(f"| {row['experiment']} | {row['condition']} | {row['shoe']} | {row['run']} | {verdict} | "
                     f"{row['removed']} | {row['area']} | {places} | {row['compare'] or '-'} |")
    return "\n".join(lines)


def main() -> int:
    problems = corpus_problems(CORPORA)
    if not problems:
        try:
            problems = guide_problems(CORPORA, GUIDES)
        except FileNotFoundError as exc:
            problems = [f"틀 파일이 없습니다: {exc.filename}"]
    if problems:
        print("[validate_cleanup] 검증 대상이 기대와 다릅니다:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    try:
        rows = validate(CORPORA, OUT_DIR, GUIDES)
    except (FileNotFoundError, ValueError) as exc:   # 로컬 파일 문제다. 메시지를 그대로 보여 준다
        print(f"[validate_cleanup] 실패: {exc}", file=sys.stderr)
        return 1
    print(table(rows))
    residue = [r for r in rows if r["verdict"] == "틀림"]
    clean_removed = [r for r in rows if r["verdict"] == "맞음" and r["removed"]]
    print(f"\n{len(rows)}장. 틀 잔류 판정 {len(residue)}장 중 덩어리를 지운 장 "
          f"{sum(1 for r in residue if r['removed'])}장. 잔류 없음 판정인데 덩어리를 지운 장 {len(clean_removed)}장.")
    print(f"비교 이미지: {OUT_DIR}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
