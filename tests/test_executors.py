from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from loom.config import ExecutorConfig
from loom.executors.base import ExecutorContext
from loom.executors.claude_code import ClaudeCodeExecutor
from loom.executors.openai_compatible import OpenAIExecutor
from loom.executors.parsing import MissingStructuredOutput, extract_yaml_block
from loom.executors.registry import UnknownExecutorProvider, build_executor
from loom.executors.mock import MockExecutor
from loom.executors.claude_code import ClaudeCodeExecutor as CCE


def test_extract_yaml_block_parses_fenced_yaml():
    text = "some preamble\n```yaml\npassed: true\ncomments: looks good\n```\ntrailer"
    parsed = extract_yaml_block(text)
    assert parsed == {"passed": True, "comments": "looks good"}


def test_extract_yaml_block_missing_raises():
    with pytest.raises(MissingStructuredOutput):
        extract_yaml_block("no fenced block here")


class _FakeProcess:
    def __init__(self, stdout: bytes, returncode: int = 0):
        self._stdout = stdout
        self.returncode = returncode

    async def communicate(self):
        return self._stdout, b""


@pytest.mark.asyncio
async def test_claude_code_executor_implement_uses_subprocess(tmp_path: Path):
    executor = ClaudeCodeExecutor()
    ctx = ExecutorContext(ticket_id=1, prompt="do the thing", worktree=tmp_path)

    with patch(
        "asyncio.create_subprocess_exec",
        new=AsyncMock(return_value=_FakeProcess(b"done")),
    ) as create_exec:
        result = await executor.implement(ctx)

    assert result.success is True
    assert result.raw_output == "done"
    args = create_exec.call_args.args
    assert args[0] == "claude"
    assert "-p" in args


@pytest.mark.asyncio
async def test_claude_code_executor_review_parses_yaml(tmp_path: Path):
    executor = ClaudeCodeExecutor()
    ctx = ExecutorContext(ticket_id=1, prompt="review this", worktree=tmp_path)
    stdout = b"```yaml\npassed: false\ncomments: needs work\n```"

    with patch(
        "asyncio.create_subprocess_exec",
        new=AsyncMock(return_value=_FakeProcess(stdout)),
    ):
        result = await executor.review(ctx)

    assert result.passed is False
    assert result.comments == "needs work"


@pytest.mark.asyncio
async def test_openai_executor_implement_posts_and_writes_response(tmp_path: Path):
    executor = OpenAIExecutor(endpoint="http://localhost:11434/v1", model="qwen3-coder")
    ctx = ExecutorContext(ticket_id=2, prompt="do the thing", worktree=tmp_path)

    fake_response = httpx.Response(
        200,
        json={"choices": [{"message": {"content": "implemented via chat completion"}}]},
        request=httpx.Request("POST", "http://localhost:11434/v1/chat/completions"),
    )

    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=fake_response)):
        result = await executor.implement(ctx)

    assert result.success is True
    notes = (tmp_path / ".loom-openai-response.md").read_text(encoding="utf-8")
    assert notes == "implemented via chat completion"


def test_registry_builds_mock_executor():
    executor = build_executor(ExecutorConfig(provider="mock"))
    assert isinstance(executor, MockExecutor)


def test_registry_builds_claude_code_executor():
    executor = build_executor(ExecutorConfig(provider="claude-code", model="opus"))
    assert isinstance(executor, CCE)
    assert executor.model == "opus"


def test_registry_rejects_unknown_provider():
    with pytest.raises(UnknownExecutorProvider):
        build_executor(ExecutorConfig(provider="not-a-real-provider"))


def test_registry_openai_requires_endpoint_and_model():
    with pytest.raises(ValueError):
        build_executor(ExecutorConfig(provider="openai"))
