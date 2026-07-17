"""Loads config_template.yml — the field descriptors `loom configure` walks
to build .loom/config.yaml. Adding a config field means adding a descriptor
here, not touching the wizard code."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

CONFIG_TEMPLATE_PATH = Path(__file__).parent / "config_template.yml"


def load_descriptors() -> list[dict]:
    return yaml.safe_load(CONFIG_TEMPLATE_PATH.read_text(encoding="utf-8"))


def get_nested(data: dict, path: str) -> Any:
    node = data
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def set_nested(data: dict, path: str, value: Any) -> None:
    parts = path.split(".")
    node = data
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value
