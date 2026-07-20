"""File-based mailbox for interactive-session prompts: the on-disk protocol
shared by InteractiveSession (writes prompt.json, reads/consumes
answer.json) and DashboardAPI/`loom answer` (reads prompt.json, writes
answer.json). `loom work` and whoever answers a prompt are normally
separate processes, so — consistent with the rest of Loom's "files are the
persistence layer" approach — this is plain JSON under
.loom/state/sessions/<ticket_id>/, not an in-memory queue.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def session_dir(state_dir: Path, ticket_id: int) -> Path:
    return state_dir / "sessions" / str(ticket_id)


def write_prompt(state_dir: Path, ticket_id: int, text: str) -> None:
    d = session_dir(state_dir, ticket_id)
    d.mkdir(parents=True, exist_ok=True)
    (d / "prompt.json").write_text(
        json.dumps({"text": text, "detected_at": datetime.now(timezone.utc).isoformat()}),
        encoding="utf-8",
    )


def read_prompt(state_dir: Path, ticket_id: int) -> dict | None:
    path = session_dir(state_dir, ticket_id) / "prompt.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def clear_prompt(state_dir: Path, ticket_id: int) -> None:
    (session_dir(state_dir, ticket_id) / "prompt.json").unlink(missing_ok=True)


def write_answer(state_dir: Path, ticket_id: int, response: str) -> None:
    d = session_dir(state_dir, ticket_id)
    d.mkdir(parents=True, exist_ok=True)
    (d / "answer.json").write_text(json.dumps({"response": response}), encoding="utf-8")


def read_answer(state_dir: Path, ticket_id: int) -> str | None:
    path = session_dir(state_dir, ticket_id) / "answer.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8")).get("response")


def clear_answer(state_dir: Path, ticket_id: int) -> None:
    (session_dir(state_dir, ticket_id) / "answer.json").unlink(missing_ok=True)
