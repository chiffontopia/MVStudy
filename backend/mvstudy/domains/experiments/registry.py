"""算法版本登记。C2 可绑定已登记的版本，A1 和 A2 再核对本次部署的执行条件。"""
from __future__ import annotations

import math
import os
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
from typing import Any

from .course_catalog import WORKER_ALGORITHMS

# 每个登记项：id + version 联合唯一。input_schema 用 JSON Schema 描述 params。
_REGISTRY: dict[tuple[str, str], dict[str, Any]] = {
    ("edge", "1"): {
        "algorithm_id": "edge",
        "algorithm_version": "1",
        "name": "边缘检测（本地样例）",
        "input_schema": {
            "type": "object",
            "required": ["input_file_id", "params"],
            "properties": {
                "input_file_id": {"type": "string", "description": "获准读取的 PNG 或 JPEG 文件编号"},
                "params": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "low": {"type": "integer", "minimum": 0, "maximum": 255, "default": 50},
                        "high": {"type": "integer", "minimum": 0, "maximum": 255, "default": 150},
                    },
                },
            },
        },
        "output_schema": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["file_id", "label"],
                "properties": {"file_id": {"type": "string"}, "label": {"type": "string"}},
            },
        },
        "timeout_s": 30,
        "entry": "local_edge",  # 执行器分派键；正式算子改为命令/环境标识
    }
}

for _item in WORKER_ALGORITHMS:
    _REGISTRY[(_item["algorithm_id"], _item["algorithm_version"])] = _item

# 固定绑定只用于无库的样例宿主；正式绑定由 C2 发布。
_CASE_ALGORITHMS: dict[tuple[str, int], list[tuple[str, str]]] = {
    ("edge-case", 1): [("edge", "1")],
}


def available(spec: dict) -> bool:
    if spec["entry"] == "local_edge":
        return True
    if find_spec("cv2") is None or find_spec("numpy") is None:
        return False
    weight = spec.get("weights")
    if weight:
        path = Path(os.environ.get(weight, ""))
        try:
            return (path.is_file() and path.stat().st_size > 0
                    and find_spec("ultralytics") is not None and find_spec("torch") is not None)
        except OSError:
            return False
    return True


def list_algorithms(case_id: str | None = None, version: int | None = None) -> list[dict[str, Any]]:
    """无库演示仅执行 edge；正式 A1 由 jobs.catalog 读取实际部署与案例绑定。"""
    if case_id is None and version is None:
        return [deepcopy(v) for v in _REGISTRY.values() if v["entry"] == "local_edge"]
    if case_id is None or version is None:
        return []
    keys = _CASE_ALGORITHMS.get((case_id, version), [])
    return [deepcopy(_REGISTRY[k]) for k in keys]


def case_version_visible(case_id: str, version: int) -> bool:
    return (case_id, version) in _CASE_ALGORITHMS


def get_algorithm(algorithm_id: str, algorithm_version: str) -> dict[str, Any] | None:
    item = _REGISTRY.get((algorithm_id, algorithm_version))
    return deepcopy(item) if item else None


def param_constraints(spec):
    """A1 describes the same relationships that A2 and the worker validate."""
    fields = spec["input_schema"]["properties"]["params"]["properties"]
    if spec["algorithm_id"] in ("edge", "canny"):
        yield {"kind": "gt", "field": "high", "other": "low", "message": "高阈值必须大于低阈值。",
               "error": "低阈值必须小于高阈值。"}
    if spec["algorithm_id"] == "hsv-segment":
        yield {"kind": "lte", "field": "hue_min", "other": "hue_max", "message": "色相下限不能大于上限。",
               "error": "色相下限不能大于上限。"}
    for field in ("filter_size", "kernel_size"):
        if field in fields:
            yield {"kind": "odd", "field": field, "message": "核尺寸必须是奇数。", "error": f"{field} 必须为奇数。"}


def validate_params(spec: dict[str, Any], params: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """按 A1 的 input_schema 校验 params：类型、范围、未知键、默认值、参数间约束。

    返回 (合并默认值后的参数, 错误信息)。错误信息非空即不合法，调用方须在入队前拒绝。
    """
    if not isinstance(params, dict):
        return {}, "params 必须是对象。"
    pspec = spec["input_schema"]["properties"]["params"]
    properties: dict[str, Any] = pspec.get("properties", {})
    additional = pspec.get("additionalProperties", True)

    for key in params:
        if key not in properties and not additional:
            return {}, f"未知参数：{key}"

    merged: dict[str, Any] = {}
    for name, rule in properties.items():
        if name in params:
            value = params[name]
            expected = rule.get("type")
            if expected == "integer":
                if isinstance(value, bool) or not isinstance(value, int):
                    return {}, f"{name} 必须是整数。"
            elif expected == "number":
                if type(value) not in (int, float) or (isinstance(value, float) and not math.isfinite(value)):
                    return {}, f"{name} 必须是数字。"
            elif expected == "string":
                if not isinstance(value, str) or "\x00" in value or not value.strip():
                    return {}, f"{name} 必须是文本。"
                if "enum" in rule and value not in rule["enum"]:
                    return {}, f"{name} 必须是以下之一：{', '.join(rule['enum'])}。"
                if "minLength" in rule and len(value) < rule["minLength"]:
                    return {}, f"{name} 至少 {rule['minLength']} 个字符。"
                if "maxLength" in rule and len(value) > rule["maxLength"]:
                    return {}, f"{name} 至多 {rule['maxLength']} 个字符。"
            elif expected == "boolean" and not isinstance(value, bool):
                return {}, f"{name} 必须是布尔值。"
            if "minimum" in rule and value < rule["minimum"]:
                return {}, f"{name} 不能小于 {rule['minimum']}。"
            if "maximum" in rule and value > rule["maximum"]:
                return {}, f"{name} 不能大于 {rule['maximum']}。"
            merged[name] = value
        elif "default" in rule:
            merged[name] = rule["default"]
        else:
            return {}, f"缺少参数：{name}"

    for rule in param_constraints(spec):
        kind, value = rule["kind"], merged[rule["field"]]
        if ((kind == "gt" and value <= merged[rule["other"]])
                or (kind == "lte" and value > merged[rule["other"]])
                or (kind == "odd" and value % 2 != 1)):
            return {}, rule["error"]
    return merged, ""
