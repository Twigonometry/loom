"""Applies Aider-style SEARCH/REPLACE edit blocks — the mechanism executors
with no native file-editing tool calling (e.g. a plain OpenAI-compatible
chat endpoint) use to make actual file changes instead of just describing
them in prose.

Format:

    <<<<<<< SEARCH path/to/file.py
    exact existing lines
    =======
    new lines
    >>>>>>> REPLACE

    <<<<<<< CREATE path/to/new_file.py
    full file content
    >>>>>>> REPLACE
"""

from __future__ import annotations

import re
from pathlib import Path

_SEARCH_REPLACE_RE = re.compile(
    r"<{7} SEARCH (?P<path>[^\n]+)\n(?P<search>.*?)\n={7}\n(?P<replace>.*?)\n>{7} REPLACE",
    re.DOTALL,
)
_CREATE_RE = re.compile(
    r"<{7} CREATE (?P<path>[^\n]+)\n(?P<content>.*?)\n>{7} REPLACE",
    re.DOTALL,
)

_PREVIEW_LIMIT = 2000


def _preview(text: str) -> str:
    if len(text) <= _PREVIEW_LIMIT:
        return text
    return text[:_PREVIEW_LIMIT] + f"\n... ({len(text) - _PREVIEW_LIMIT} more characters truncated)"

EDIT_FORMAT_INSTRUCTIONS = """\
You cannot edit files directly. Express every change as a fenced edit block
instead, using exactly this format (one block per change):

To modify an existing file:
<<<<<<< SEARCH path/to/file.py
the exact existing lines to replace
=======
the new lines
>>>>>>> REPLACE

To create a new file:
<<<<<<< CREATE path/to/new_file.py
full file content
>>>>>>> REPLACE

The SEARCH section must match the existing file's content exactly and
uniquely — it will be rejected if it matches zero or more than one
location. Paths are relative to the repository root. Do not include any
explanation outside these blocks.
"""


class EditApplyError(Exception):
    pass


def apply_edit_blocks(worktree: Path, text: str) -> list[Path]:
    changed: list[Path] = []

    for match in _CREATE_RE.finditer(text):
        path = worktree / match.group("path").strip()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(match.group("content") + "\n", encoding="utf-8")
        changed.append(path)

    for match in _SEARCH_REPLACE_RE.finditer(text):
        path = worktree / match.group("path").strip()
        if not path.exists():
            raise EditApplyError(f"SEARCH/REPLACE block targets missing file: {path}")
        original = path.read_text(encoding="utf-8")
        search = match.group("search")
        occurrences = original.count(search)
        if occurrences != 1:
            raise EditApplyError(
                f"SEARCH block for {path} matched {occurrences} times (expected exactly 1)"
            )
        path.write_text(original.replace(search, match.group("replace"), 1), encoding="utf-8")
        changed.append(path)

    if not changed:
        raise EditApplyError(
            f"No SEARCH/REPLACE or CREATE blocks found in model output. "
            f"Raw output was:\n{_preview(text)}"
        )

    return changed
