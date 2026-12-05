#!/usr/bin/env python3
"""把旧版 review.json 补齐可测属性分母，并把笼统的 complete 改名为 complete_declared。

只增减 coverage 字段，不改动 checks、findings、context 或证据路径；
分母由设计快照与运行视口复算，不手工填写。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ui_acceptance.metrics import measurable_total, rate_text  # noqa: E402


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def upgrade(review: dict, design: dict, actual: dict) -> dict:
    coverage = review.setdefault("coverage", {})
    if "denominator" not in coverage:
        denominator, per_element = measurable_total(design, actual["viewport"])
        coverage["denominator"] = denominator
        coverage["per_element"] = per_element
        coverage["elements_in_view"] = len(per_element)
    if "complete" in coverage:
        coverage["complete_declared"] = coverage.pop("complete")
    coverage["rate"] = rate_text(coverage["checks"], coverage["denominator"])
    return review


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="补齐旧版 review.json 的覆盖率字段")
    parser.add_argument("--review", required=True, type=Path)
    parser.add_argument("--design", required=True, type=Path)
    parser.add_argument("--actual", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)

    review = upgrade(load(args.review), load(args.design), load(args.actual))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(args.out), "coverage": review["coverage"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
