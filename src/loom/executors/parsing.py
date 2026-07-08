"""Shared helper for executors that talk to a text-completion model: pull a
fenced YAML block out of free-form model output."""

from __future__ import annotations

import re

import yaml

_FENCE_RE = re.compile(r"```(?:yaml)?\s*\n(.*?)```", re.DOTALL)


class MissingStructuredOutput(Exception):
    pass


def extract_yaml_block(text: str) -> object:
    match = _FENCE_RE.search(text)
    if not match:
        raise MissingStructuredOutput(
            "Expected a fenced ```yaml``` block in the model output, found none"
        )
    try:
        return yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        raise MissingStructuredOutput(f"Fenced block was not valid YAML: {exc}") from exc
