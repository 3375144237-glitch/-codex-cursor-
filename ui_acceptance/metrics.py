"""覆盖率口径：只统计能在当前视口内测到的设计属性。

可测属性 = 每个可见设计元素各 1 项 presence + 4 项几何 + 所有非空样式属性。
声明检查数除以这个分母，才是该页真实的覆盖率；声明检查数本身不是。
"""
from __future__ import annotations

GEOMETRY = ("x", "y", "width", "height")


def in_view(bbox, viewport, epsilon=0.1):
    return (
        bbox["x"] >= 0
        and bbox["y"] >= 0
        and bbox["x"] + bbox["width"] <= viewport["width"] + epsilon
        and bbox["y"] + bbox["height"] <= viewport["height"] + epsilon
    )


def measurable_count(element):
    return 1 + len(GEOMETRY) + sum(1 for value in element.get("style", {}).values() if value is not None)


def measurable_total(design, viewport):
    """返回 (分母, 每元素属性数)。只计视口内元素，与 engine 的可测范围一致。"""
    per_element, total = {}, 0
    for element in design["elements"]:
        if not in_view(element["bbox"], viewport):
            continue
        count = measurable_count(element)
        per_element[element["id"]] = count
        total += count
    return total, per_element


def rate_text(numerator, denominator):
    if not denominator:
        return "分母未提供"
    return f"{round(numerator / denominator * 100, 1)}%"
