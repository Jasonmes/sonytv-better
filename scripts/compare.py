#!/usr/bin/env python3
"""Compare real resource summaries only when device and test conditions match."""
import argparse
from pathlib import Path

from common import SafetyError, initialize, read_json


def compare(before, after):
    for key in ("device_id", "conditions", "interval_seconds", "repeats"):
        if not before.get(key) or before.get(key) != after.get(key):
            raise SafetyError(f"Non-comparable measurement field: {key}")
    if before.get("label") != "before" or after.get("label") != "after":
        raise SafetyError("Expected an original before and an after summary")
    if not before.get("valid_resource_baseline") or not after.get("valid_resource_baseline"):
        raise SafetyError("At least three valid resource samples are required")
    lines = ["# 实测对比", "", "设备与条件字段一致；仍须人工确认内容、网络及温度条件相同。以下变化仅代表本次样本，不代表因果或统计显著性。", "", "| 指标 | 优化前中位数 | 优化后中位数 | 差值（后−前） | 有效样本数 |", "| --- | ---: | ---: | ---: | --- |"]
    for key, first in before["summary"].items():
        second = after["summary"].get(key, {})
        a, b = first.get("median"), second.get("median")
        if a is None or b is None:
            lines.append(f"| {key} | 未测/不可用 | 未测/不可用 | — | {first.get('n', 0)}/{second.get('n', 0)} |")
        else:
            lines.append(f"| {key} | {a} | {b} | {round(b - a, 3)} | {first['n']}/{second['n']} |")
    lines.extend(["", f"前证据：`{before['evidence']}`", f"后证据：`{after['evidence']}`", "", "未测项目不得按零值解读；影音、待机、重启及 Mac 关机独立性另行验收。"])
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    initialize()
    try:
        text = compare(read_json(args.before), read_json(args.after))
        # Never replace a previously saved report silently.
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(text)
        print(args.output)
    except (SafetyError, OSError, ValueError) as exc:
        parser.exit(2, f"STOP: {exc}\n")
