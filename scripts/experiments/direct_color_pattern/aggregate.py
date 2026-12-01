"""판정 JSON을 모아 조건별·신발별 판정 개수 표를 만든다.

판정 화면이 내려받게 한 judgments_<신발>.json 들과 make_judging.py가 만든
key.json을 읽어 가린 ID를 조건으로 되돌린다. 표는 judging/aggregate_table.md에,
평가 이유는 조건·신발별로 묶어 judging/aggregate_reasons.md에 쓴다.

    uv run python scripts/experiments/direct_color_pattern/aggregate.py judgments_*.json
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from scripts.experiments.direct_color_pattern.make_judging import (  # noqa: E402
    ACCURACY_CHOICES, FEATURE_CHOICES, HEEL_CHOICES, load_features,
)
from scripts.experiments.direct_color_pattern.run_experiment import (  # noqa: E402
    CONDITIONS, OUT_DIR, RUNS,
)

FEATURE_UNJUDGED = "미판정"
HEEL_UNJUDGED = "뒤축 미판정"
ACCURACY_UNJUDGED = "정확도 미판정"
RATED = "판정"   # 답이 하나라도 있는 장 수
COLUMNS = (*FEATURE_CHOICES, FEATURE_UNJUDGED, *HEEL_CHOICES, HEEL_UNJUDGED,
           *ACCURACY_CHOICES, ACCURACY_UNJUDGED)


def load_exports(paths) -> list[dict]:
    """판정 JSON들을 읽는다. 같은 ID가 두 파일에 있으면 어느 판정을 쓸지 모르므로 거부한다."""
    docs, seen = [], {}
    for path in map(Path, paths):
        doc = json.loads(path.read_text(encoding="utf-8"))
        for image_id in doc["judgments"]:
            if image_id in seen:
                raise ValueError(f"같은 이미지 ID {image_id}가 두 파일에 있습니다: {seen[image_id]}, {path}")
            seen[image_id] = path
        docs.append(doc)
    return docs


def count(
    judgment_docs: list[dict],
    key: dict[str, dict],
    features: dict[str, list[str]],
) -> dict[tuple[str, str], Counter]:
    """{(신발, 조건): Counter(판정값 → 개수)}. 특징 판정은 특징과 장을 모두 합한다.

    key.json에 있는데 어느 판정 파일에도 없는 장은 모든 특징, 뒤축, 패턴 정확도를 미판정으로 센다.
    """
    judged: dict[str, dict] = {}
    for doc in judgment_docs:
        judged.update(doc["judgments"])

    counts: dict[tuple[str, str], Counter] = {}
    for image_id, entry in key.items():
        bucket = counts.setdefault((entry["shoe"], entry["condition"]), Counter())
        judgment = judged.get(image_id) or {}
        answers = judgment.get("features") or {}
        feature_values = [answers.get(f) for f in features.get(entry["shoe"], [])]
        for value in feature_values:
            bucket[value or FEATURE_UNJUDGED] += 1
        bucket[judgment.get("heel") or HEEL_UNJUDGED] += 1
        bucket[judgment.get("pattern_accuracy") or ACCURACY_UNJUDGED] += 1
        if any(feature_values) or judgment.get("heel") or judgment.get("pattern_accuracy"):
            bucket[RATED] += 1
    return counts


def to_markdown(
    counts: dict[tuple[str, str], Counter],
    key: dict[str, dict],
    features: dict[str, list[str]],
) -> str:
    """명단(features.json)의 신발 × 조건마다 한 줄. 이미지·판정이 없는 조합도 0으로 나온다."""
    available = Counter((e["shoe"], e["condition"]) for e in key.values())
    shoes = list(features) + sorted({e["shoe"] for e in key.values()} - set(features))
    lines = [
        "| 신발 | 조건 | 기대 | 있음 | 판정 | " + " | ".join(COLUMNS) + " |",
        "|" + "---|" * (len(COLUMNS) + 5),
    ]
    for shoe in shoes:
        for condition in CONDITIONS:
            bucket = counts.get((shoe, condition), Counter())
            cells = [RUNS, available[(shoe, condition)], bucket[RATED], *(bucket[c] for c in COLUMNS)]
            lines.append(f"| {shoe} | {condition} | " + " | ".join(map(str, cells)) + " |")
    return "\n".join(lines) + "\n"


def reasons_markdown(judgment_docs: list[dict], key: dict[str, dict]) -> str:
    """평가 이유를 신발 → 조건 순으로 묶는다. 조건 이름은 집계 뒤에만 드러난다."""
    grouped: dict[tuple[str, str], list[tuple[int, str, str, str]]] = {}
    for doc in judgment_docs:
        for image_id, judgment in doc["judgments"].items():
            reason = (judgment.get("reason") or "").strip()
            if not reason:
                continue
            entry = key[image_id]
            grouped.setdefault((entry["shoe"], entry["condition"]), []).append(
                (entry["run"], image_id, judgment.get("pattern_accuracy") or ACCURACY_UNJUDGED, reason))

    lines = ["# 평가 이유", ""]
    for shoe in sorted({shoe for shoe, _ in grouped}):
        lines += [f"## {shoe}", ""]
        for condition in CONDITIONS:
            items = sorted(grouped.get((shoe, condition), []))
            if not items:
                continue
            lines += [f"### {condition}", ""]
            lines += [f"- run {run} ({image_id}, {accuracy}): {reason}"
                      for run, image_id, accuracy, reason in items]
            lines.append("")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    """표는 출력하고 judging/aggregate_table.md에, 평가 이유는 judging/aggregate_reasons.md에 쓴다."""
    judging = OUT_DIR / "judging"
    key = json.loads((judging / "key.json").read_text(encoding="utf-8"))
    features = load_features()
    docs = load_exports(argv)
    table = to_markdown(count(docs, key, features), key, features)
    (judging / "aggregate_table.md").write_text(table, encoding="utf-8")
    (judging / "aggregate_reasons.md").write_text(reasons_markdown(docs, key), encoding="utf-8")
    print(table)
    print(f"표: {judging / 'aggregate_table.md'}")
    print(f"평가 이유: {judging / 'aggregate_reasons.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
