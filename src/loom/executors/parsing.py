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


def extract_tickets_list(parsed: object) -> list[dict]:
    """Pull the `tickets` list out of a Planner response's parsed YAML.

    `parsed.get("tickets", [])` looks safe but isn't: if the model emits
    `tickets:` with no value (or `tickets: null`), the key *exists* so the
    dict default never kicks in and `.get()` returns None — which then
    blows up `len()` two layers away in Planner. Normalize that here, at
    the source, instead of trusting every caller to re-derive this.
    """
    tickets = parsed.get("tickets") if isinstance(parsed, dict) else parsed
    if tickets is None:
        return []
    if not isinstance(tickets, list):
        raise MissingStructuredOutput(
            f"Expected 'tickets' to be a list, got {type(tickets).__name__}: {tickets!r}"
        )
    return tickets
