"""Reads/writes .loom/state/scheduler.json: the on-disk snapshot that `loom
status` and the dashboard consume. Git/files remain the source of truth —
this is a convenience mirror of current queue/agent/worktree state."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

STATE_FILENAME = "scheduler.json"


def write_state(state_dir: Path, snapshot: dict) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    snapshot = {**snapshot, "updated_at": datetime.now(timezone.utc).isoformat()}
    (state_dir / STATE_FILENAME).write_text(
        json.dumps(snapshot, indent=2), encoding="utf-8"
    )


def read_state(state_dir: Path) -> dict:
    path = state_dir / STATE_FILENAME
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))
