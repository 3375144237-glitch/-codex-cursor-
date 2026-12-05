#!/usr/bin/env python3
"""校验两份交付文档里的每个数字都能追到 review.json，且引用的证据文件真实存在。

退出码：0 全部对得上；1 存在不一致；2 输入缺失。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ui_acceptance.metrics import measurable_total  # noqa: E402

IMAGE = re.compile(r"\.(?:png|jpe?g|webp|gif)$", re.IGNORECASE)


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def referenced_images(text: str) -> list[str]:
    # 代码块里的三反引号会打乱行内代码配对，先整体剔除。
    text = re.sub(r"^```.*?^```", "", text, flags=re.S | re.M)
    found = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text)
    found += re.findall(r"(?<!`)`([^`\n]+)`(?!`)", text)
    return [p for p in found if IMAGE.search(p) and "://" not in p]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="校验生成的交付文档")
    parser.add_argument("--review", required=True, type=Path)
    parser.add_argument("--report-dir", required=True, type=Path)
    parser.add_argument("--design", type=Path)
    parser.add_argument("--actual", type=Path)
    args = parser.parse_args(argv)

    doc1_path = args.report_dir / "01-逐元素比对.md"
    doc2_path = args.report_dir / "02-修复记录.md"
    prov_path = args.report_dir / "provenance.json"
    for required in (args.review, doc1_path, prov_path):
        if not required.exists():
            print(f"缺少输入：{required}", file=sys.stderr)
            return 2

    review = load(args.review)
    provenance = load(prov_path)["rows"]
    doc1 = doc1_path.read_text(encoding="utf-8")
    errors: list[str] = []

    def fail(message: str) -> None:
        errors.append(message)

    active = [c for c in review["checks"] if c.get("reason") != "本轮范围外"]

    prov01 = [row["check_id"] for row in provenance if row["doc"] == "01"]
    if sorted(prov01) != sorted(c["id"] for c in active):
        fail(f"文档一来源行与 check 不一一对应：check {len(active)} 条，来源 {len(prov01)} 条")

    missing = [c["id"] for c in active if c["id"] not in doc1]
    if missing:
        fail(f"文档一缺少 check：{', '.join(missing[:5])}" + ("…" if len(missing) > 5 else ""))

    counts = {"pass": 0, "unknown": 0}
    for check in active:
        if check["result"] in counts:
            counts[check["result"]] += 1
    if doc1.count("| 通过 |") != counts["pass"]:
        fail(f"「通过」行数 {doc1.count('| 通过 |')} ≠ review pass {counts['pass']}")
    if doc1.count("| 未测 |") != counts["unknown"]:
        fail(f"「未测」行数 {doc1.count('| 未测 |')} ≠ review unknown {counts['unknown']}")

    confirmed = [f for f in review.get("findings", []) if f.get("status") == "confirmed"]
    for finding in confirmed:
        if finding["id"] not in doc1:
            fail(f"未修复项未写入文档一：{finding['id']}")
    if doc1.count("| 未修复（已确认） |") != len(confirmed):
        fail(f"「未修复」行数 {doc1.count('| 未修复（已确认） |')} ≠ confirmed {len(confirmed)}")

    denominator = review.get("coverage", {}).get("denominator")
    if denominator is None and args.design and args.actual:
        denominator, _ = measurable_total(load(args.design), load(args.actual)["viewport"])
    if not denominator:
        fail("review.json 缺少 coverage.denominator，无法复算覆盖率")
    else:
        declared = len(active)
        expected_cell = f"{declared} / {denominator} = {round(declared / denominator * 100, 1)}%"
        match = re.search(r"\| 覆盖率 \| ([^|]+) \|", doc1)
        if not match or match.group(1).strip() != expected_cell:
            actual_cell = match.group(1).strip() if match else "未找到覆盖率行"
            fail(f"文档一覆盖率行不符：文档写「{actual_cell}」，复算应为「{expected_cell}」")
        summary = re.search(r"覆盖率\s*=\s*(.+)", doc1)
        if not summary or summary.group(1).strip() != expected_cell:
            fail("文档一统计块的覆盖率与复算不符")

    if doc2_path.exists():
        doc2 = doc2_path.read_text(encoding="utf-8")
        for row in provenance:
            if row["doc"] == "02" and row["row"] not in doc2:
                fail(f"文档二缺少修复行：{row['row']}")
        for row in provenance:
            if row["doc"] == "02" and row.get("retest") == "resolved" and "resolved" not in doc2:
                fail("文档二标记 resolved 但正文未体现")
        if "（缺失）" in doc2:
            fail("文档二三图对照存在缺失文件")
        doc = doc2 + "\n" + doc1
        for image in referenced_images(doc):
            if not (args.report_dir / image).resolve().exists():
                fail(f"引用的证据文件不存在：{image}")

    if errors:
        for error in errors:
            print(f"不一致：{error}", file=sys.stderr)
        return 1

    print(json.dumps({"status": "ok", "rows": len(provenance)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
