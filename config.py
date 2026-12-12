# -*- coding: utf-8 -*-
"""系统设置持久化：公式、公差、样式列表、预置文本、默认注意事项。"""
import json
import os
import sys

from calculator import (
    DEFAULT_FORMULAS, DEFAULT_TOLERANCE, DEFAULT_STYLES,
    DEFAULT_TEXTS, DEFAULT_REMARK,
)

# 打包后以程序所在目录为准
if getattr(sys, "frozen", False):
    _ROOT = os.path.dirname(os.path.abspath(sys.executable))
else:
    _ROOT = os.path.dirname(os.path.abspath(__file__))

CONFIG_PATH = os.path.join(_ROOT, "config.json")


def default_config() -> dict:
    return {
        "formulas": {k: dict(v) for k, v in DEFAULT_FORMULAS.items()},
        "tolerance": dict(DEFAULT_TOLERANCE),
        "rounding": "round",
        "styles": {k: list(v) for k, v in DEFAULT_STYLES.items()},
        "texts": {k: list(v) for k, v in DEFAULT_TEXTS.items()},
        "remark": DEFAULT_REMARK,
    }


def load_config(path: str = None) -> dict:
    """读取配置；文件缺失或损坏时返回默认配置。"""
    path = path or CONFIG_PATH
    cfg = default_config()
    if not os.path.exists(path):
        return cfg
    try:
        with open(path, "r", encoding="utf-8") as f:
            loaded = json.load(f)
    except (OSError, ValueError):
        return cfg

    for key in ("formulas", "tolerance", "styles", "texts"):
        if isinstance(loaded.get(key), dict):
            for sub_key, value in loaded[key].items():
                if key == "formulas" and sub_key in cfg["formulas"] and isinstance(value, dict):
                    cfg["formulas"][sub_key].update(value)
                elif key != "formulas" and sub_key in cfg[key]:
                    cfg[key][sub_key] = value
    if loaded.get("rounding") in ("round", "ceil", "floor"):
        cfg["rounding"] = loaded["rounding"]
    if isinstance(loaded.get("remark"), str):
        cfg["remark"] = loaded["remark"]
    return cfg


def save_config(config: dict, path: str = None) -> None:
    path = path or CONFIG_PATH
    with open(path, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
