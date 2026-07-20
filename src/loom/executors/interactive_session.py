"""Drives a `claude -p` process through a real PTY (see pty_session.py) so
that if it hits a permission prompt — which blocks forever over a plain pipe
with no TTY to answer on — the prompt can be detected and answered, either
automatically (against the autonomous-mode allow-list) or by a human via the
file-based mailbox (mailbox.py), since `loom work` and whoever answers are
normally different processes.

Best-effort by nature: Claude Code's interactive prompt UI isn't a
documented, stable contract, so detection is heuristic (regex patterns +
an idle-time gate) and tunable via .loom/prompt_patterns.yaml rather than
hardcoded. `InteractiveSession` takes an already-constructed `pty` object
(matching PtySession's read/write/is_alive/exit_code interface) via
dependency injection, so it's fully testable with a fake pty feeding canned
output chunks — no real process or PTY needed.
"""

from __future__ import annotations

import asyncio
import fnmatch
import re
import time
from pathlib import Path
from typing import Protocol

import yaml

from loom.scheduler import mailbox

DEFAULT_IDLE_SECONDS = 1.0
DEFAULT_PATTERNS = [
    r"^\s*\d+\.\s",  # numbered menu, e.g. "1. Yes"
    r"❯",  # cursor glyph next to a selected option
    r"\(y/n\)",
    r"trust the files in this (folder|directory)",
]
MAILBOX_POLL_SECONDS = 0.4
LOOP_SLEEP_SECONDS = 0.02


class Pty(Protocol):
    def read(self, size: int = 4096) -> str: ...
    def write(self, data: str) -> None: ...
    def is_alive(self) -> bool: ...
    @property
    def exit_code(self) -> int | None: ...


def load_prompt_patterns(path: Path | None) -> list[str]:
    if not path or not path.exists():
        return DEFAULT_PATTERNS
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data.get("patterns", DEFAULT_PATTERNS)


def default_prompt_patterns_yaml() -> str:
    return yaml.safe_dump(
        {"idle_seconds": DEFAULT_IDLE_SECONDS, "patterns": DEFAULT_PATTERNS}, sort_keys=False
    )


class PromptDetector:
    def __init__(self, patterns: list[str] | None = None, idle_seconds: float = DEFAULT_IDLE_SECONDS):
        # MULTILINE so `^`/`$` anchors (e.g. the numbered-menu pattern) match
        # per-line within the joined multi-line tail, not just string start/end.
        self._patterns = [re.compile(p, re.MULTILINE) for p in (patterns or DEFAULT_PATTERNS)]
        self._idle_seconds = idle_seconds

    def looks_like_prompt(self, buffer: str, last_output_at: float, now: float) -> bool:
        if now - last_output_at < self._idle_seconds:
            return False
        tail = "\n".join(buffer.splitlines()[-5:])
        return any(p.search(tail) for p in self._patterns)


def match_allow_list(prompt_text: str, permissions: dict) -> bool:
    """Best-effort autonomous auto-resolution: true if the prompt text
    mentions a path matching an allowed edit glob, or a command matching an
    allowed bash pattern's fixed prefix."""
    allow = permissions.get("allow", {})

    tokens = re.findall(r"[\w./\\-]+", prompt_text)
    for glob in allow.get("edit", []):
        # fnmatch treats "**/*.py" literally — it won't match a bare
        # top-level filename with no directory prefix (e.g. "foo.py"), so
        # also try the pattern with a leading "**/ " stripped.
        bare_glob = glob[3:] if glob.startswith("**/") else glob
        if any(fnmatch.fnmatch(token, glob) or fnmatch.fnmatch(token, bare_glob) for token in tokens):
            return True

    for cmd in allow.get("bash", []):
        prefix = cmd.split("*")[0].strip()
        if prefix and prefix in prompt_text:
            return True

    return False


class InteractiveSession:
    def __init__(
        self,
        pty: Pty,
        ticket_id: int,
        state_dir: Path,
        detector: PromptDetector | None = None,
        permissions: dict | None = None,
    ):
        self.pty = pty
        self.ticket_id = ticket_id
        self.state_dir = state_dir
        self.detector = detector or PromptDetector()
        self.permissions = permissions
        self._buffer = ""

    async def run(self) -> tuple[str, int]:
        full_output = ""
        last_output_at = time.monotonic()

        while True:
            chunk = self.pty.read()
            if chunk:
                self._buffer += chunk
                full_output += chunk
                last_output_at = time.monotonic()

            now = time.monotonic()
            if self._buffer and self.detector.looks_like_prompt(self._buffer, last_output_at, now):
                await self._resolve_prompt(self._buffer)
                self._buffer = ""
                last_output_at = time.monotonic()
                continue

            if not chunk and not self.pty.is_alive():
                break

            if not chunk:
                await asyncio.sleep(LOOP_SLEEP_SECONDS)

        exit_code = self.pty.exit_code
        return full_output, exit_code if exit_code is not None else 0

    async def _resolve_prompt(self, text: str) -> None:
        if self.permissions and match_allow_list(text, self.permissions):
            # Explicitly select numbered option 1 (the affirmative/accept
            # choice by the same convention the numbered-menu detection
            # pattern assumes) rather than a bare Enter — verified against a
            # real interactive process that a blank Enter does *not*
            # reliably default to "yes".
            self.pty.write("1\r")
            return

        mailbox.write_prompt(self.state_dir, self.ticket_id, text)
        while mailbox.read_answer(self.state_dir, self.ticket_id) is None:
            await asyncio.sleep(MAILBOX_POLL_SECONDS)

        answer = mailbox.read_answer(self.state_dir, self.ticket_id)
        mailbox.clear_prompt(self.state_dir, self.ticket_id)
        mailbox.clear_answer(self.state_dir, self.ticket_id)
        self.pty.write(answer + "\r")
