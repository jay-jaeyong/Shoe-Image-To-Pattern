"""판정 JSON을 모아 조건별·신발별 판정 개수 표를 만든다.

판정 화면이 내려받게 한 judgments_<신발>.json 들과 make_judging.py가 만든
key.json을 읽어 가린 ID를 조건으로 되돌린다. 표는 judging/aggregate_table.md에,
평가 이유는 조건·신발별로 묶어 judging/aggregate_reasons.md에 쓴다.

    uv run python scripts/experiments/direct_color_pattern/aggregate.py judgments_*.json
    uv run python scripts/experiments/direct_color_pattern/aggregate.py --experiment heel_toe judgments_*.json
    uv run python scripts/experiments/direct_color_pattern/aggregate.py --experiment template_top judgments_*.json

실험 3(template_top)은 요인별 효과 표(R51)를 judging/aggregate_factors.md에, 보정 일치도(R50)를
judging/aggregate_calibration.md에 더 쓴다.

실험 4(v2_template)와 실험 5(toe_label)는 채택 판정을 judging/aggregate_verdict.md에, 보정 일치도를
judging/aggregate_calibration.md에 더 쓴다. 실험 5의 판정 파일에는 runs.jsonl에서 센 MAX_TOKENS 시도 수도 들어간다.

    uv run python scripts/experiments/direct_color_pattern/aggregate.py --experiment toe_label judgments_*.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from scripts.experiments.direct_color_pattern.make_judging import (  # noqa: E402
    ACCURACY_CHOICES, CALIBRATION, CIRCLED, FEATURE_CHOICES, LAYOUTS, V2_TOE_CHOICES, V2_ZONES, ZONE_CHOICES,
    Layout, load_features,
)

FEATURE_UNJUDGED = "미판정"
HEEL_UNJUDGED = "뒤축 미판정"
TOE_UNJUDGED = "앞코 미판정"
ACCURACY_UNJUDGED = "정확도 미판정"
ZONE_UNJUDGED = "구역 미판정"
BEST = "가장 나음"
PASSED = "장별 합격"
RATED = "판정"   # 답이 하나라도 있는 장 수
DEFAULT_LAYOUT = LAYOUTS["direct"]


def _zone_column(index: int, choice: str) -> str:
    return f"{CIRCLED[index]}{choice}"


def columns(layout: Layout) -> tuple[str, ...]:
    features = (*FEATURE_CHOICES, FEATURE_UNJUDGED) if layout.use_features else ()
    zones = tuple(_zone_column(i, c) for i in range(len(layout.zones)) for c in ZONE_CHOICES)
    zones += (ZONE_UNJUDGED,) if layout.zones else ()
    toe = (*layout.toe_choices, TOE_UNJUDGED) if layout.toe_choices else ()
    best = (BEST,) if layout.pick_best else ()
    passed = (PASSED,) if layout.count_passes else ()
    return (*features, *zones, *layout.heel_choices, HEEL_UNJUDGED,
            *toe, *ACCURACY_CHOICES, ACCURACY_UNJUDGED, *best, *passed)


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
    layout: Layout = DEFAULT_LAYOUT,
) -> dict[tuple[str, str], Counter]:
    """{(신발, 조건): Counter(판정값 → 개수)}. 특징 판정은 특징과 장을 모두 합한다.

    key.json에 있는데 어느 판정 파일에도 없는 장은 모든 특징, 뒤축, 패턴 정확도를 미판정으로 센다.
    """
    judged: dict[str, dict] = {}
    for doc in judgment_docs:
        judged.update(doc["judgments"])
    best_ids = {doc.get("best") for doc in judgment_docs} - {None}

    counts: dict[tuple[str, str], Counter] = {}
    for image_id, entry in key.items():
        bucket = counts.setdefault((entry["shoe"], entry["condition"]), Counter())
        judgment = judged.get(image_id) or {}
        answers = judgment.get("features") or {}
        feature_values = [answers.get(f) for f in features.get(entry["shoe"], [])]
        for value in feature_values:
            bucket[value or FEATURE_UNJUDGED] += 1
        zone_answers = judgment.get("zones") or {}
        zone_values = [zone_answers.get(z) for z in layout.zones]
        for i, value in enumerate(zone_values):
            bucket[_zone_column(i, value) if value else ZONE_UNJUDGED] += 1
        if image_id in best_ids:
            bucket[BEST] += 1
        if layout.count_passes and v2_image_passes(judgment):
            bucket[PASSED] += 1
        bucket[judgment.get("heel") or HEEL_UNJUDGED] += 1
        if layout.toe_choices:
            bucket[judgment.get("toe_cut") or TOE_UNJUDGED] += 1
        bucket[judgment.get("pattern_accuracy") or ACCURACY_UNJUDGED] += 1
        if (any(feature_values) or any(zone_values) or judgment.get("heel") or judgment.get("toe_cut")
                or judgment.get("pattern_accuracy")):
            bucket[RATED] += 1
    return counts


def to_markdown(
    counts: dict[tuple[str, str], Counter],
    key: dict[str, dict],
    features: dict[str, list[str]],
    layout: Layout = DEFAULT_LAYOUT,
) -> str:
    """명단(features.json)의 신발 × 조건마다 한 줄. 이미지·판정이 없는 조합도 0으로 나온다."""
    cols = columns(layout)
    available = Counter((e["shoe"], e["condition"]) for e in key.values())
    shoes = list(features) + sorted({e["shoe"] for e in key.values()} - set(features))
    lines = [
        "| 신발 | 조건 | 기대 | 있음 | 판정 | " + " | ".join(cols) + " |",
        "|" + "---|" * (len(cols) + 5),
    ]
    for shoe in shoes:
        for condition in layout.conditions:
            bucket = counts.get((shoe, condition), Counter())
            cells = [layout.runs, available[(shoe, condition)], bucket[RATED], *(bucket[c] for c in cols)]
            lines.append(f"| {shoe} | {condition} | " + " | ".join(map(str, cells)) + " |")
    return "\n".join(lines) + "\n"


def reasons_markdown(judgment_docs: list[dict], key: dict[str, dict],
                     layout: Layout = DEFAULT_LAYOUT) -> str:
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
        for condition in layout.conditions:
            items = sorted(grouped.get((shoe, condition), []))
            if not items:
                continue
            lines += [f"### {condition}", ""]
            lines += [f"- run {run} ({image_id}, {accuracy}): {reason}"
                      for run, image_id, accuracy, reason in items]
            lines.append("")
    return "\n".join(lines) + "\n"


# ── 실험 3: 요인별 효과 (R51) ──────────────────────────────────────────────
# 장 점수 = 맞음인 구역 수(0~6) + 뒤축 "절반씩 나뉨"이면 1 + 패턴 정확도(나쁨 0, 보통 1, 좋음 2).
# 판정이 빠진 항목은 0점이다.
GOOD_HEEL = "절반씩 나뉨"
ACCURACY_SCORE = {"나쁨": 0, "보통": 1, "좋음": 2}
IMPROVE_MIN = 6        # 8종 중 6종 이상에서 나아져야 채택
REGRESSION_MAX = 3     # 퇴행 장이 3장 이상이면 기각
FACTORS = {
    # 요인: (다른 요인의 수준, 기준 조건, 바꾼 조건)
    "틀": [("notop", "current_notop", "open_notop"), ("top", "current_top", "open_top")],
    "top": [("current", "current_notop", "current_top"), ("open", "open_notop", "open_top")],
}


def image_score(judgment: dict) -> int:
    zones = judgment.get("zones") or {}
    return (sum(1 for v in zones.values() if v == "맞음")
            + (1 if judgment.get("heel") == GOOD_HEEL else 0)
            + ACCURACY_SCORE.get(judgment.get("pattern_accuracy"), 0))


def regressed(before: dict, after: dict) -> bool:
    """기준 장에서 맞던 구역(또는 절반씩 나뉜 뒤축)이 바꾼 장에서 틀렸는가."""
    zones_a, zones_b = before.get("zones") or {}, after.get("zones") or {}
    if any(v == "맞음" and zones_b.get(z) == "틀림" for z, v in zones_a.items()):
        return True
    return (before.get("heel") == GOOD_HEEL and after.get("heel") is not None
            and after.get("heel") != GOOD_HEEL)


def factor_effects(judgment_docs: list[dict], key: dict[str, dict], layout: Layout) -> dict[str, list[dict]]:
    """요인마다, 다른 요인의 수준별로 기준 → 바꾼 조건의 신발별 개선 수, 점수 차이, 퇴행 장 수."""
    judged: dict[str, dict] = {}
    for doc in judgment_docs:
        judged.update(doc["judgments"])
    by_cell: dict[tuple[str, str], dict[int, dict]] = {}
    for image_id, entry in key.items():
        by_cell.setdefault((entry["shoe"], entry["condition"]), {})[entry["run"]] = judged.get(image_id) or {}
    shoes = sorted({shoe for shoe, _ in by_cell})

    effects: dict[str, list[dict]] = {}
    for factor, splits in FACTORS.items():
        rows = []
        for split, base, changed in splits:
            row = {"split": split, "base": base, "changed": changed, "improved": 0, "same": 0,
                   "worse": 0, "score_diff": 0, "regressions": 0, "images": 0}
            for shoe in shoes:
                a, b = by_cell.get((shoe, base), {}), by_cell.get((shoe, changed), {})
                if not a or not b:
                    continue
                score_a = [image_score(j) for j in a.values()]
                score_b = [image_score(j) for j in b.values()]
                diff = sum(score_b) / len(score_b) - sum(score_a) / len(score_a)
                row["improved" if diff > 0 else "worse" if diff < 0 else "same"] += 1
                row["score_diff"] += sum(score_b) - sum(score_a)
                row["images"] += len(b)
                row["regressions"] += sum(1 for run, j in b.items() if run in a and regressed(a[run], j))
            rows.append(row)
        effects[factor] = rows
    return effects


def meets_r51(rows: list[dict]) -> bool:
    """두 수준 모두에서 나아지고, 6종 이상 개선, 퇴행 장 3장 미만."""
    return all(r["score_diff"] > 0 and r["improved"] >= IMPROVE_MIN and r["regressions"] < REGRESSION_MAX
               for r in rows)


def factor_markdown(effects: dict[str, list[dict]]) -> str:
    lines = [
        "# 요인별 효과 (R51)", "",
        "장 점수 = 맞음인 구역 수 + 뒤축 '절반씩 나뉨'이면 1 + 패턴 정확도(나쁨 0, 보통 1, 좋음 2).",
        "신발별 개선은 두 회차 평균 점수 비교, 퇴행 장은 같은 회차 번호의 기준 장에서 맞던 구역이나",
        "절반씩 나뉜 뒤축이 바꾼 장에서 틀린 경우다.", "",
        "| 요인 | 다른 요인 수준 | 비교 | 나아진 신발 | 같은 신발 | 나빠진 신발 | 점수 차이 합 | 퇴행 장 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for factor, rows in effects.items():
        for r in rows:
            lines.append(f"| {factor} | {r['split']} | {r['base']} → {r['changed']} | {r['improved']} | "
                         f"{r['same']} | {r['worse']} | {r['score_diff']} | {r['regressions']}/{r['images']} |")
    lines.append("")
    for factor, rows in effects.items():
        lines.append(f"- {factor}: R51 기준 {'충족' if meets_r51(rows) else '미충족'}")
    return "\n".join(lines) + "\n"


# ── 실험 3: 보정 일치도 (R50) ─────────────────────────────────────────────
CALIBRATION_LIMIT = 3   # 3장 이상 달라지면 실험 간 비교를 쓰지 않는다


def calibration_report(judgment_docs: list[dict], key: dict[str, dict], compare_heel: bool = True) -> dict:
    """보정 장의 판정이 앞 실험과 몇 장 달라졌는지. 실험 4는 항목이 달라 정확도만 본다."""
    judged: dict[str, dict] = {}
    for doc in judgment_docs:
        judged.update(doc["judgments"])
    report = {"total": 0, "judged": 0, "changed": 0, "accuracy_changed": 0, "heel_changed": 0, "items": []}
    for image_id, entry in sorted(key.items()):
        if entry.get("condition") != CALIBRATION:
            continue
        report["total"] += 1
        before, now = entry["calibration"], judged.get(image_id) or {}
        if not (now.get("pattern_accuracy") or now.get("heel")):
            continue
        report["judged"] += 1
        accuracy_changed = now.get("pattern_accuracy") != before["pattern_accuracy"]
        heel_changed = compare_heel and now.get("heel") != before["heel"]
        report["accuracy_changed"] += accuracy_changed
        report["heel_changed"] += heel_changed
        report["changed"] += accuracy_changed or heel_changed
        report["items"].append({"id": image_id, "shoe": entry["shoe"], "source": before,
                                "now": {"pattern_accuracy": now.get("pattern_accuracy"), "heel": now.get("heel")}})
    report["comparable"] = report["changed"] < CALIBRATION_LIMIT
    return report


def calibration_markdown(report: dict) -> str:
    lines = [
        "# 보정 일치도 (R50)", "",
        f"- 보정 장: {report['total']}장, 판정한 장: {report['judged']}장",
        f"- 실험 2와 달라진 장: {report['changed']}장 (패턴 정확도 {report['accuracy_changed']}장, "
        f"뒤축 {report['heel_changed']}장)",
        f"- 실험 간 비교: {'쓸 수 있음' if report['comparable'] else '쓰지 않음 (3장 이상 달라짐)'}", "",
        "| 새 ID | 신발 | 실험 2 조건·회차 | 실험 2 정확도 | 지금 정확도 | 실험 2 뒤축 | 지금 뒤축 |",
        "|---|---|---|---|---|---|---|",
    ]
    for item in report["items"]:
        src, now = item["source"], item["now"]
        lines.append(f"| {item['id']} | {item['shoe']} | {src['condition']} run {src['run']} | "
                     f"{src['pattern_accuracy']} | {now['pattern_accuracy']} | {src['heel']} | {now['heel']} |")
    return "\n".join(lines) + "\n"


# ── 실험 4: 장별 합격과 채택·기각 (R60) ─────────────────────────────────
V2_CONTROL, V2_CANDIDATE = "mirror_top", "v2_top"
V2_HEEL_PASS = ("절반씩 나뉨", "양쪽에 온전히 중복")
V2_PASS_ZONES = (V2_ZONES[0], V2_ZONES[3], V2_ZONES[4])     # vamp 한 장, tongue 없음, 신발끈 없음
V2_PANEL_ZONE = V2_ZONES[5]                                  # 실물에 없는 패널·모양이 없다
V2_REJECT_ZONES = (V2_ZONES[2], V2_ZONES[8], V2_ZONES[6], V2_ZONES[7])   # 발목 입구 메움, 평면 아님, 틀 흔적, 좌우
V2_PANEL_MIN_SHOES = 5      # 8종 중 5종 이상에서 대조군보다 나아야 채택
V2_PASS_DROP_LIMIT = 4      # 장별 합격이 대조군보다 4장 이상 줄면 채택하지 않는다
V2_REJECT_MARGIN = 3        # 기각 항목이 대조군보다 3장 이상 많으면 기각


def v2_image_passes(judgment: dict) -> bool:
    """앞코 합격 + 뒤축 합격 + vamp 한 장 + tongue 없음 + 신발끈 없음."""
    zones = judgment.get("zones") or {}
    return (judgment.get("toe_cut") == V2_TOE_CHOICES[0]
            and judgment.get("heel") in V2_HEEL_PASS
            and all(zones.get(z) == "맞음" for z in V2_PASS_ZONES))


def v2_verdict(judgment_docs: list[dict], key: dict[str, dict]) -> dict:
    """R60 판정. 패널 항목은 신발 단위(두 장 중 맞음 수 비교), 합격·기각 항목은 장 수로 센다."""
    judged: dict[str, dict] = {}
    for doc in judgment_docs:
        judged.update(doc["judgments"])
    cells: dict[tuple[str, str], list[dict]] = {}
    for image_id, entry in key.items():
        if entry["condition"] in (V2_CONTROL, V2_CANDIDATE):
            cells.setdefault((entry["shoe"], entry["condition"]), []).append(judged.get(image_id) or {})

    def wrong(condition: str, zone: str) -> int:
        return sum(1 for (_, c), js in cells.items() if c == condition
                   for j in js if (j.get("zones") or {}).get(zone) == "틀림")

    shoes = sorted({shoe for shoe, _ in cells})
    panel_better = sum(
        1 for shoe in shoes
        if sum((j.get("zones") or {}).get(V2_PANEL_ZONE) == "맞음" for j in cells.get((shoe, V2_CANDIDATE), []))
        > sum((j.get("zones") or {}).get(V2_PANEL_ZONE) == "맞음" for j in cells.get((shoe, V2_CONTROL), []))
    )
    passes = {c: sum(v2_image_passes(j) for (_, cc), js in cells.items() if cc == c for j in js)
              for c in (V2_CONTROL, V2_CANDIDATE)}
    reject_counts = {z: {c: wrong(c, z) for c in (V2_CONTROL, V2_CANDIDATE)} for z in V2_REJECT_ZONES}
    reject = any(n[V2_CANDIDATE] - n[V2_CONTROL] >= V2_REJECT_MARGIN for n in reject_counts.values())
    adopt = (panel_better >= V2_PANEL_MIN_SHOES
             and passes[V2_CONTROL] - passes[V2_CANDIDATE] < V2_PASS_DROP_LIMIT)
    return {"panel_better_shoes": panel_better, "shoes": len(shoes), "pass": passes, "reject_counts": reject_counts,
            "decision": "기각" if reject else "채택" if adopt else "미채택"}


def v2_verdict_markdown(verdict: dict) -> str:
    lines = [
        "# v2 틀 채택 판정 (R60)", "",
        f"- 결정: **{verdict['decision']}**",
        f"- '실물에 없는 패널·모양이 없다'가 대조군보다 나은 신발: {verdict['panel_better_shoes']}/{verdict['shoes']} "
        f"(채택에 {V2_PANEL_MIN_SHOES}종 이상 필요)",
        f"- 장별 합격: 대조군(mirror_top) {verdict['pass'][V2_CONTROL]}장, v2_top {verdict['pass'][V2_CANDIDATE]}장 "
        f"({V2_PASS_DROP_LIMIT}장 이상 줄면 채택하지 않음)", "",
        "| 기각 항목(틀림 장 수) | mirror_top | v2_top |", "|---|---|---|",
    ]
    for zone, n in verdict["reject_counts"].items():
        lines.append(f"| {zone} | {n[V2_CONTROL]} | {n[V2_CANDIDATE]} |")
    lines += ["", f"v2_top이 대조군보다 {V2_REJECT_MARGIN}장 이상 많은 항목이 하나라도 있으면 기각."]
    return "\n".join(lines) + "\n"


# ── 실험 5: 토캡 절개 라벨 채택·기각 (R68) ───────────────────────────────
TOE_CONTROL, TOE_CANDIDATE = "v2_base", "v2_toelabel"
TOE_ARTEFACT_ZONE = V2_ZONES[6]   # 틀의 선·글자가 남지 않았다
TOE_ADOPT_MARGIN = 3              # 토캡 합격이 대조군보다 3장 이상 많아야 채택
TOE_ARTEFACT_MARGIN = 2           # 틀 흔적 틀림이 2장 이상 많으면 기각
TOE_PASS_DROP_LIMIT = 3           # 장별 합격이 3장 이상 줄면 기각
MAX_OUTPUT_TOKENS = 16384
NEAR_LIMIT = 0.95                 # 출력+사고 토큰이 한도의 95% 이상이면 한도까지 쓴 것으로 본다


def toe_verdict(judgment_docs: list[dict], key: dict[str, dict]) -> dict:
    """R68 판정. 토캡 합격·틀 흔적·장별 합격은 장 수로, 나아진·나빠진 신발은 신발별 토캡 합격 수로 센다."""
    judged: dict[str, dict] = {}
    for doc in judgment_docs:
        judged.update(doc["judgments"])
    cells: dict[tuple[str, str], list[dict]] = {}
    for image_id, entry in key.items():
        if entry["condition"] in (TOE_CONTROL, TOE_CANDIDATE):
            cells.setdefault((entry["shoe"], entry["condition"]), []).append(judged.get(image_id) or {})

    def toe_passes(js) -> int:
        return sum(j.get("toe_cut") == V2_TOE_CHOICES[0] for j in js)

    def total(condition: str, measure) -> int:
        return sum(measure(js) for (_, c), js in cells.items() if c == condition)

    conditions = (TOE_CONTROL, TOE_CANDIDATE)
    toe = {c: total(c, toe_passes) for c in conditions}
    artefact = {c: total(c, lambda js: sum((j.get("zones") or {}).get(TOE_ARTEFACT_ZONE) == "틀림" for j in js))
                for c in conditions}
    passes = {c: total(c, lambda js: sum(v2_image_passes(j) for j in js)) for c in conditions}
    shoes = sorted({shoe for shoe, _ in cells})
    diffs = [toe_passes(cells.get((s, TOE_CANDIDATE), [])) - toe_passes(cells.get((s, TOE_CONTROL), []))
             for s in shoes]
    improved, worse = sum(d > 0 for d in diffs), sum(d < 0 for d in diffs)
    reject = (artefact[TOE_CANDIDATE] - artefact[TOE_CONTROL] >= TOE_ARTEFACT_MARGIN
              or passes[TOE_CONTROL] - passes[TOE_CANDIDATE] >= TOE_PASS_DROP_LIMIT)
    adopt = toe[TOE_CANDIDATE] - toe[TOE_CONTROL] >= TOE_ADOPT_MARGIN and improved > worse
    return {"toe_pass": toe, "improved_shoes": improved, "worse_shoes": worse, "shoes": len(shoes),
            "artefact": artefact, "pass": passes, "decision": "기각" if reject else "채택" if adopt else "미채택"}


def max_tokens_report(rows: list[dict], limit: int = MAX_OUTPUT_TOKENS) -> dict:
    """runs.jsonl의 시도 중 MAX_TOKENS로 끝난 수와, 그중 출력+사고 토큰이 한도 근처까지 간 수.

    출력 토큰 한도에는 사고 토큰도 들어가므로 두 값을 더해 본다.
    """
    report = {"attempts": 0, "max_tokens": 0, "near_limit": 0, "items": []}
    for row in rows:
        for attempt in row.get("attempts") or []:
            report["attempts"] += 1
            if attempt.get("finish_reason") != "MAX_TOKENS":
                continue
            usage = attempt.get("usage") or {}
            output, thoughts = usage.get("output_tokens") or 0, usage.get("thoughts_tokens") or 0
            near = output + thoughts >= limit * NEAR_LIMIT
            report["max_tokens"] += 1
            report["near_limit"] += near
            report["items"].append({"condition": row["condition"], "shoe": row["shoe"], "run": row["run"],
                                    "output_tokens": output, "thoughts_tokens": thoughts, "near_limit": near})
    return report


def toe_verdict_markdown(verdict: dict, tokens: dict) -> str:
    toe, art, passes = verdict["toe_pass"], verdict["artefact"], verdict["pass"]
    lines = [
        "# 토캡 절개 라벨 채택 판정 (R68)", "",
        f"- 결정: **{verdict['decision']}**",
        f"- 토캡 합격('{V2_TOE_CHOICES[0]}'): 대조군({TOE_CONTROL}) {toe[TOE_CONTROL]}장, "
        f"{TOE_CANDIDATE} {toe[TOE_CANDIDATE]}장 (채택에 {TOE_ADOPT_MARGIN}장 이상 많아야 함)",
        f"- 토캡 합격이 나아진 신발 {verdict['improved_shoes']}종, 나빠진 신발 {verdict['worse_shoes']}종 "
        f"(전체 {verdict['shoes']}종, 채택에 나아진 신발이 더 많아야 함)",
        f"- '{TOE_ARTEFACT_ZONE}'가 틀림인 장: {TOE_CONTROL} {art[TOE_CONTROL]}장, {TOE_CANDIDATE} "
        f"{art[TOE_CANDIDATE]}장 ({TOE_ARTEFACT_MARGIN}장 이상 많으면 기각)",
        f"- 장별 합격: {TOE_CONTROL} {passes[TOE_CONTROL]}장, {TOE_CANDIDATE} {passes[TOE_CANDIDATE]}장 "
        f"({TOE_PASS_DROP_LIMIT}장 이상 줄면 기각)", "",
        f"## 출력 토큰 한도({MAX_OUTPUT_TOKENS})", "",
        f"- 전체 시도: {tokens['attempts']}회",
        f"- MAX_TOKENS로 끝난 시도: {tokens['max_tokens']}회",
        f"- 그중 출력+사고 토큰이 한도({MAX_OUTPUT_TOKENS}) 근처까지 쓴 것: {tokens['near_limit']}회 "
        f"({round(NEAR_LIMIT * 100)}% 이상)",
    ]
    if tokens["items"]:
        lines += ["", "| 조건 | 신발 | 회차 | 출력 토큰 | 사고 토큰 | 한도 근처 |", "|---|---|---|---|---|---|"]
        lines += [f"| {i['condition']} | {i['shoe']} | {i['run']} | {i['output_tokens']} | {i['thoughts_tokens']} | "
                  f"{'예' if i['near_limit'] else '아니오'} |" for i in tokens["items"]]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    """표는 출력하고 judging/aggregate_table.md에, 평가 이유는 judging/aggregate_reasons.md에 쓴다."""
    parser = argparse.ArgumentParser(description="판정 JSON을 집계합니다.")
    parser.add_argument("--experiment", choices=sorted(LAYOUTS), default="direct",
                        help="direct: 2026-11-30 실험, heel_toe: 2026-12-01 후속 실험, template_top: 실험 3, v2_template: 실험 4, toe_label: 실험 5")
    parser.add_argument("exports", nargs="+", help="judgments_<신발>.json 파일들")
    args = parser.parse_args(argv)
    layout = LAYOUTS[args.experiment]
    judging = layout.out_dir / "judging"
    key = json.loads((judging / "key.json").read_text(encoding="utf-8"))
    features = load_features() if layout.use_features else {shoe: [] for shoe in layout.shoes}
    docs = load_exports(args.exports)
    table = to_markdown(count(docs, key, features, layout), key, features, layout)
    (judging / "aggregate_table.md").write_text(table, encoding="utf-8")
    (judging / "aggregate_reasons.md").write_text(reasons_markdown(docs, key, layout),
                                                  encoding="utf-8")
    print(table)
    print(f"표: {judging / 'aggregate_table.md'}")
    print(f"평가 이유: {judging / 'aggregate_reasons.md'}")
    if args.experiment == "template_top":
        factors = factor_markdown(factor_effects(docs, key, layout))
        calibration = calibration_markdown(calibration_report(docs, key))
        (judging / "aggregate_factors.md").write_text(factors, encoding="utf-8")
        (judging / "aggregate_calibration.md").write_text(calibration, encoding="utf-8")
        print(factors)
        print(calibration)
    if args.experiment == "v2_template":
        verdict = v2_verdict_markdown(v2_verdict(docs, key))
        calibration = calibration_markdown(calibration_report(docs, key, compare_heel=False))
        (judging / "aggregate_verdict.md").write_text(verdict, encoding="utf-8")
        (judging / "aggregate_calibration.md").write_text(calibration, encoding="utf-8")
        print(verdict)
        print(calibration)
    if args.experiment == "toe_label":
        runs_log = layout.out_dir / "runs.jsonl"
        rows = [json.loads(line) for line in runs_log.read_text(encoding="utf-8").splitlines() if line]
        verdict = toe_verdict_markdown(toe_verdict(docs, key), max_tokens_report(rows))
        calibration = calibration_markdown(calibration_report(docs, key, compare_heel=False))
        (judging / "aggregate_verdict.md").write_text(verdict, encoding="utf-8")
        (judging / "aggregate_calibration.md").write_text(calibration, encoding="utf-8")
        print(verdict)
        print(calibration)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
