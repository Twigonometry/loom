import json
from pathlib import Path

import pytest

from loom.executors.base import ExecutorContext
from loom.executors.logging_executor import LoggingExecutor
from loom.executors.mock import MockExecutor


def _read_entries(log_path: Path) -> list[dict]:
    return [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.asyncio
async def test_successful_call_logs_ok_entry(tmp_path: Path):
    log_path = tmp_path / "logs" / "executor_calls.jsonl"
    executor = LoggingExecutor(MockExecutor(), log_path)
    ctx = ExecutorContext(ticket_id=1, prompt="do the thing", worktree=tmp_path)

    await executor.implement(ctx)

    entries = _read_entries(log_path)
    assert len(entries) == 1
    entry = entries[0]
    assert entry["name"] == "MockExecutor.implement"
    assert entry["status"] == "OK"
    assert entry["attributes"] == {"ticket_id": 1, "verb": "implement", "executor": "MockExecutor"}
    assert entry["inputs"]["prompt"] == "do the thing"
    assert entry["outputs"]["raw_output"] == "mock implement output"
    assert entry["error"] is None
    assert entry["duration_s"] >= 0
    assert "start_time" in entry


@pytest.mark.asyncio
async def test_failed_call_logs_error_entry_and_reraises(tmp_path: Path):
    class _BoomExecutor:
        async def plan(self, ctx):
            raise ValueError("the model actually said something unparseable")

        async def implement(self, ctx): ...
        async def review(self, ctx): ...
        async def fix(self, ctx): ...

    log_path = tmp_path / "executor_calls.jsonl"
    executor = LoggingExecutor(_BoomExecutor(), log_path)
    ctx = ExecutorContext(ticket_id=2, prompt="plan this", worktree=tmp_path)

    with pytest.raises(ValueError, match="unparseable"):
        await executor.plan(ctx)

    entries = _read_entries(log_path)
    assert len(entries) == 1
    entry = entries[0]
    assert entry["status"] == "ERROR"
    assert entry["outputs"] is None
    assert "ValueError" in entry["error"]
    assert "unparseable" in entry["error"]


@pytest.mark.asyncio
async def test_multiple_calls_append_multiple_jsonl_lines(tmp_path: Path):
    log_path = tmp_path / "executor_calls.jsonl"
    executor = LoggingExecutor(MockExecutor(), log_path)
    ctx = ExecutorContext(ticket_id=3, prompt="p", worktree=tmp_path)

    await executor.plan(ctx)
    await executor.implement(ctx)
    await executor.review(ctx)
    await executor.fix(ctx)

    entries = _read_entries(log_path)
    assert [e["attributes"]["verb"] for e in entries] == ["plan", "implement", "review", "fix"]


@pytest.mark.asyncio
async def test_creates_log_parent_directory_if_missing(tmp_path: Path):
    log_path = tmp_path / "nested" / "dir" / "executor_calls.jsonl"
    executor = LoggingExecutor(MockExecutor(), log_path)
    ctx = ExecutorContext(ticket_id=1, prompt="p", worktree=tmp_path)

    await executor.implement(ctx)

    assert log_path.exists()
