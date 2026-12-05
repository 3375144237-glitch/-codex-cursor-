#!/usr/bin/env python3
"""从 review.json 生成两份交付文档：文档一逐元素比对，文档二修复记录。

所有数值都来自输入文件，生成器只做计算与排版。只依赖标准库，
可以脱离浏览器、图像库和采集环境单独运行与校验。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ui_acceptance.metrics import measurable_total, rate_text  # noqa: E402

GEOMETRY = ("x", "y", "width", "height")
REASON_BLOCK = {
    "未找到可靠对应元素": "K4",
    "设计元素超出当前采集范围": "K4",
    "运行元素被视口裁切，需补采集": "K4",
    "多个元素匹配，需确认": "K4",
    "设计与运行逻辑宽度不同，需提供对应断点设计或明确约束": "K2",
    "属性不可读取或没有设计依据": "K1",
    "文案未声明为固定内容，保留样式检查": "K8",
}


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def esc(value) -> str:
    if value is None:
        return "未读到"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).replace("|", "\\|").replace("\n", " ")


def signed(value) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{value:+g}" if value else "0"
    return "—"


def rel(path: Path | None, out_dir: Path) -> str | None:
    if path is None:
        return None
    return Path(os.path.relpath(path.resolve(), out_dir.resolve())).as_posix()


def coverage_of(review: dict, design=None, actual=None) -> dict:
    cov = review.get("coverage", {})
    declared = cov.get("checks", sum(1 for c in review.get("checks", []) if c.get("reason") != "本轮范围外"))
    denominator = cov.get("denominator")
    if denominator is None and design is not None and actual is not None:
        denominator, _ = measurable_total(design, actual["viewport"])
    if denominator:
        rate = rate_text(declared, denominator)
    else:
        denominator = declared
        rate = "分母未提供（缺 review.coverage.denominator 与快照），不可用于跨项目比较"
    return {"declared": declared, "denominator": denominator, "rate": rate, "elements": cov.get("elements")}


def state_of(check: dict) -> str:
    if check.get("reason") == "本轮范围外":
        return "范围外"
    if check["result"] == "pass":
        return "通过"
    if check["result"] == "fail":
        confirmed = bool(check.get("mapping_confirmed")) and bool(check.get("basis_complete"))
        return "未修复（已确认）" if confirmed else "候选（待确认）"
    return "未测"


def basis_of(check: dict) -> str:
    return "measured" if check["result"] in ("pass", "fail") else "missing"


def header_table(review: dict, coverage: dict) -> str:
    context = review.get("context", {})
    environment = context.get("environment", {})
    viewport = review.get("actual", {}).get("viewport", {})
    lines = [
        "| 字段 | 内容 |",
        "|---|---|",
        f"| 用例 / 状态 | {esc(review.get('case'))} / {esc(review.get('state'))} |",
        f"| 设计基线 | `{esc(context.get('baseline'))}` |",
        f"| 设计版本 | {esc(review.get('design', {}).get('version'))} |",
        f"| 平台 | {esc(review.get('actual', {}).get('platform'))} |",
        f"| 运行环境 | {esc(json.dumps(environment, ensure_ascii=False, sort_keys=True))} |",
        f"| 视口 | {esc(viewport.get('width'))} × {esc(viewport.get('height'))} |",
        f"| 覆盖率 | {coverage['declared']} / {coverage['denominator']} = {coverage['rate']} |",
    ]
    warnings = review.get("warnings") or []
    if warnings:
        lines.append(f"| 警告 | {'；'.join(esc(w) for w in warnings)} |")
    return "\n".join(lines)


def summary_block(review: dict, coverage: dict) -> str:
    counts = {"pass": 0, "fail": 0, "unknown": 0, "out": 0}
    for check in review["checks"]:
        if check.get("reason") == "本轮范围外":
            counts["out"] += 1
        else:
            counts[check["result"]] += 1
    total = counts["pass"] + counts["fail"] + counts["unknown"]
    effective = counts["pass"] / total if total else 0
    findings = review.get("findings", [])
    confirmed = sum(1 for f in findings if f.get("status") == "confirmed")
    candidate = sum(1 for f in findings if f.get("status") != "confirmed")
    return f"""```
元素: {coverage['elements']}   可测属性: {coverage['denominator']}   声明检查: {coverage['declared']}
通过: {counts['pass']}   未修复: {confirmed}   候选: {candidate}   未测: {counts['unknown']}   范围外: {counts['out']}

覆盖率     = {coverage['declared']} / {coverage['denominator']} = {coverage['rate']}
有效通过率 = {counts['pass']} / ({counts['pass']} + {counts['fail']} + {counts['unknown']}) = {round(effective * 100, 1)}%
```"""


def element_table(review: dict, evidence: dict) -> str:
    rows = ["| 元素 | 属性 | 设计值 | 实际值 | 差值 | 状态 | 依据 | 证据 |",
            "|---|---|---|---|---|---|---|---|"]
    for check in review["checks"]:
        if check.get("reason") == "本轮范围外":
            continue
        row = [
            f"`{esc(check['design_id'])}` / {esc(check.get('element'))}",
            esc(check["property"]),
            esc(check.get("expected")),
            esc(check.get("actual")),
            signed(check.get("delta")),
            state_of(check),
            basis_of(check),
            f"`{esc(check['id'])}`" + (f" / `{esc(evidence[check['id']])}`" if check["id"] in evidence else ""),
        ]
        rows.append("| " + " | ".join(row) + " |")
    return "\n".join(rows)


def unfixed_section(review: dict, evidence: dict) -> str:
    findings = [f for f in review.get("findings", []) if f.get("status") == "confirmed"]
    if not findings:
        return "本轮无已确认未修复项。\n"
    blocks = []
    for finding in findings:
        proof = evidence.get(finding["id"]) or finding.get("evidence") or "无截图证据"
        blocks.append("\n".join([
            f"### {finding['id']} · {esc(finding.get('element'))} / {esc(finding.get('property'))}",
            "",
            f"- 设计值：{esc(finding.get('expected'))}",
            f"- 实际值：{esc(finding.get('actual'))}",
            f"- 差值：{signed(finding.get('delta'))}",
            f"- 设计节点：`{esc(finding.get('design_id'))}`",
            f"- 运行定位：`{esc(finding.get('actual_id'))}`",
            f"- 设计链接：{esc(finding.get('figma_url')) or '设计中未提供'}",
            f"- 优先级：{esc(finding.get('priority'))}",
            f"- 证据：`{esc(proof)}`",
            f"- 修复建议：{esc(finding.get('recommendation'))}",
        ]))
    return "\n\n".join(blocks) + "\n"


def blocked_section(review: dict) -> str:
    unknown = [c for c in review["checks"] if c["result"] == "unknown" and c.get("reason") != "本轮范围外"]
    if not unknown:
        return "本轮无未测项（unknown = 0）。\n"
    grouped: dict[str, list] = {}
    for check in unknown:
        grouped.setdefault(check.get("reason") or "未说明", []).append(check)
    blocks = []
    for reason, items in sorted(grouped.items(), key=lambda kv: -len(kv[1])):
        blocks.append("\n".join([
            f"### 卡点 {REASON_BLOCK.get(reason, '待人工判定')}：{esc(reason)}",
            "",
            f"- 影响属性数：{len(items)}",
            f"- 涉及元素：{'、'.join(sorted({esc(i['design_id']) for i in items}))}",
            f"- 证据：`review.json` 中对应 check 的 `reason` 字段",
            "- 解除条件：待人工填写（缺依据 / 缺环境 / 采集器限制）",
            "- 验证方式：解除后重跑同一配置，确认该项由 unknown 变为 pass 或 fail",
        ]))
    return "\n".join(blocks) + "\n"


def conclusion_block(coverage: dict) -> str:
    return f"""```
在已声明的 {coverage['declared']} 项属性内，逐项结果见上表。
本页可测属性共 {coverage['denominator']} 项，覆盖率 {coverage['rate']}。
未覆盖的 {coverage['denominator'] - coverage['declared']} 项属性，本报告不作任何结论。
```"""


def render_doc1(review: dict, coverage: dict, evidence: dict) -> str:
    return "\n\n".join([
        f"# 文档一：逐元素比对（{esc(review.get('case'))} / {esc(review.get('state'))}）",
        "> 本文件由 `scripts/gen_deliverables.py` 从 `review.json` 生成，请勿手工编辑数值。",
        "## 0. 声明",
        header_table(review, coverage),
        "## 1. 统计",
        summary_block(review, coverage),
        "## 2. 逐元素比对",
        element_table(review, evidence),
        "## 3. 未修复明细",
        unfixed_section(review, evidence),
        "## 4. 未测与无法修复（卡点）",
        blocked_section(review),
        "## 5. 结论",
        conclusion_block(coverage),
    ]) + "\n"


def doc2_rows(before: dict, after: dict, evidence: dict) -> tuple[str, list[dict]]:
    after_checks = {c["id"]: c for c in after["checks"]}
    retest = {r["id"]: r["result"] for r in after.get("retest", [])}
    rows = ["| 修复ID | 关联问题 | 元素 / 属性 | 设计值 | 修复前 | 修复后 | 差值变化 | 复验 |",
            "|---|---|---|---|---|---|---|---|"]
    provenance = []
    for index, finding in enumerate(before.get("findings", []), start=1):
        fid = f"FIX-{index:03d}"
        check = after_checks.get(finding["id"])
        result = retest.get(finding["id"], "not_rechecked")
        rows.append("| " + " | ".join([
            fid,
            f"`{esc(finding['id'])}`",
            f"{esc(finding.get('element'))} / {esc(finding.get('property'))}",
            esc(finding.get("expected")),
            esc(finding.get("actual")),
            esc(check.get("actual") if check else None),
            f"{signed(finding.get('delta'))} → {signed(check.get('delta') if check else None)}",
            result,
        ]) + " |")
        provenance.append({"doc": "02", "row": fid, "check_id": finding["id"], "retest": result})
    if not before.get("findings"):
        rows.append("| — | 本轮无修复前差异 | — | — | — | — | — | — |")
    return "\n".join(rows), provenance


def image_table(images: dict) -> str:
    rows = ["| 图 | 文件 |", "|---|---|"]
    for label, path in images.items():
        rows.append(f"| {label} | {f'![]({path})' if path else '（缺失）'} |")
    return "\n".join(rows)


def text_section(before: dict, after: dict, evidence: dict) -> str:
    retest = {r["id"]: r["result"] for r in after.get("retest", [])}
    after_checks = {c["id"]: c for c in after["checks"]}
    blocks = []
    for index, finding in enumerate(before.get("findings", []), start=1):
        check = after_checks.get(finding["id"])
        lines = [
            f"### FIX-{index:03d}",
            "",
            f"- **现象**：`{esc(finding.get('element'))}` 的 `{esc(finding.get('property'))}`，设计 {esc(finding.get('expected'))}，实际 {esc(finding.get('actual'))}，差 {signed(finding.get('delta'))}。",
            "- **原因**：待核实（必须由执行人填写，未填不计入提升统计）。",
            "- **改动**：待填（文件:行 + diff 片段）。",
            f"- **影响面与副作用**：复验 {retest.get(finding['id'], 'not_rechecked')}；"
            f"修复后该属性实际值 {esc(check.get('actual') if check else None)}；"
            "其余检查是否变化需对照第 1 节完整表。",
        ]
        if finding["id"] in evidence:
            lines.append(f"- **修复前局部证据**：`{evidence[finding['id']]}`")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n" if blocks else "本轮无修复项。\n"


def render_doc2(before: dict, after: dict, coverage_b: dict, coverage_a: dict,
                images: dict, evidence: dict, label: str) -> tuple[str, list[dict]]:
    retest = {r["id"]: r["result"] for r in after.get("retest", [])}
    rows_md, provenance = doc2_rows(before, after, evidence)
    before_fail = sum(1 for c in before["checks"] if c["result"] == "fail")
    after_fail = sum(1 for c in after["checks"] if c["result"] == "fail")
    resolved = sum(1 for v in retest.values() if v == "resolved")
    still = sum(1 for v in retest.values() if v == "still_present")
    not_re = sum(1 for v in retest.values() if v == "not_rechecked")
    same_baseline = before.get("context", {}).get("baseline") == after.get("context", {}).get("baseline")
    body = "\n\n".join([
        f"# 文档二：修复记录（{esc(label)}）",
        "> 本文件由 `scripts/gen_deliverables.py` 对比两轮 `review.json` 生成，请勿手工编辑数值。",
        "## 0. 声明",
        "\n".join([
            "| 字段 | 内容 |",
            "|---|---|",
            f"| 修复前基线 | `{esc(before.get('context', {}).get('baseline'))}` |",
            f"| 修复后基线 | `{esc(after.get('context', {}).get('baseline'))}` |",
            f"| 基线一致 | {'是' if same_baseline else '否（对照无效）'} |",
            f"| 修复前覆盖率 | {coverage_b['declared']} / {coverage_b['denominator']} = {coverage_b['rate']} |",
            f"| 修复后覆盖率 | {coverage_a['declared']} / {coverage_a['denominator']} = {coverage_a['rate']} |",
        ]),
        "## 1. 逐条修复",
        rows_md,
        "## 2. 三图对照",
        image_table(images),
        "## 3. 文字说明",
        "> 每条修复必须补齐四段：现象 / 原因 / 改动 / 影响面与副作用。",
        "> 原因与代码位置未核实时写「待核实」，不许猜测。",
        text_section(before, after, evidence),
        "## 4. 提升结论",
        f"""```
本轮已确认差异: {before_fail} 条
已修复并由复验确认: {resolved} 条（still_present {still}，not_rechecked {not_re}）
未修复: {after_fail} 条
依据完整性: {'基线一致，对照有效' if same_baseline else '基线变化，对照无效'}

已声明属性范围内: fail {before_fail} → {after_fail}
覆盖率: {coverage_b['rate']} → {coverage_a['rate']}
```""",
        f"""> 以上结论仅覆盖已声明的 {coverage_a['declared']} 项属性。
> 未覆盖的 {coverage_a['denominator'] - coverage_a['declared']} 项属性、阴影/渐变/遮挡、字体实际字形、交互态、其他屏宽，本记录不作任何结论。""",
    ]) + "\n"
    return body, provenance


def collect_evidence(review: dict, review_path: Path, out_dir: Path) -> dict:
    evidence = {}
    for finding in review.get("findings", []):
        raw = finding.get("evidence")
        if not raw:
            continue
        path = Path(raw)
        if not path.is_absolute():
            path = review_path.parent / path
        evidence[finding["id"]] = rel(path, out_dir) or raw
    return evidence


def pick_image(explicit, fallbacks: list[Path], out_dir: Path) -> str | None:
    candidates = [Path(explicit)] if explicit else [p for p in fallbacks if p and p.exists()]
    return rel(candidates[0], out_dir) if candidates else None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="从 review.json 生成两份交付文档")
    parser.add_argument("--review", required=True, type=Path, help="文档一所依据的本轮 review.json")
    parser.add_argument("--out", required=True, type=Path, help="输出目录")
    parser.add_argument("--design", type=Path, help="设计快照，仅在 review.json 缺分母时用于复算")
    parser.add_argument("--actual", type=Path, help="运行快照，仅在 review.json 缺分母时用于复算")
    parser.add_argument("--before", type=Path, help="修复前 review.json")
    parser.add_argument("--after", type=Path, help="修复后 review.json")
    parser.add_argument("--design-image", type=Path)
    parser.add_argument("--before-image", type=Path)
    parser.add_argument("--after-image", type=Path)
    parser.add_argument("--label", default="本轮", help="文档二标题标签")
    args = parser.parse_args(argv)

    review = load(args.review)
    design = load(args.design) if args.design else None
    actual = load(args.actual) if args.actual else None
    coverage = coverage_of(review, design, actual)

    args.out.mkdir(parents=True, exist_ok=True)
    evidence = collect_evidence(review, args.review, args.out)
    (args.out / "01-逐元素比对.md").write_text(render_doc1(review, coverage, evidence), encoding="utf-8")

    provenance = [
        {"doc": "01", "row": f"{check['design_id']}/{check['property']}", "check_id": check["id"]}
        for check in review["checks"] if check.get("reason") != "本轮范围外"
    ]

    if args.before and args.after:
        before, after = load(args.before), load(args.after)
        coverage_b = coverage_of(before, design, actual)
        coverage_a = coverage_of(after, design, actual)
        evidence_b = collect_evidence(before, args.before, args.out)
        images = {
            "设计": pick_image(args.design_image, [args.before.parent / "design.png"], args.out),
            "修复前": pick_image(args.before_image, [args.before.parent / "actual.png", args.before.parent / "actual-source.png"], args.out),
            "修复后": pick_image(args.after_image, [args.after.parent / "after-actual.png", args.after.parent / "actual.png"], args.out),
        }
        body, prov2 = render_doc2(before, after, coverage_b, coverage_a, images, evidence_b, args.label)
        (args.out / "02-修复记录.md").write_text(body, encoding="utf-8")
        provenance.extend(prov2)

    (args.out / "provenance.json").write_text(
        json.dumps({"rows": provenance}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"out": str(args.out), "rows": len(provenance), "coverage": coverage["rate"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
