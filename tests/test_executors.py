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
async def test_claude_code_executor_passes_anthropic_env_vars(tmp_path: Path):
    executor = ClaudeCodeExecutor(
        anthropic_base_url="http://localhost:11434",
        anthropic_auth_token="local-token",
        anthropic_api_key="local-key",
    )
    ctx = ExecutorContext(ticket_id=1, prompt="do the thing", worktree=tmp_path)

    with patch(
        "asyncio.create_subprocess_exec",
        new=AsyncMock(return_value=_FakeProcess(b"done")),
    ) as create_exec:
        await executor.implement(ctx)

    env = create_exec.call_args.kwargs["env"]
    assert env["ANTHROPIC_BASE_URL"] == "http://localhost:11434"
    assert env["ANTHROPIC_AUTH_TOKEN"] == "local-token"
    assert env["ANTHROPIC_API_KEY"] == "local-key"


@pytest.mark.asyncio
async def test_claude_code_executor_omits_anthropic_env_vars_when_unset(tmp_path: Path, monkeypatch):
    # This process may itself be running inside a Claude Code session with
    # these already set — clear them so the test verifies Loom doesn't add
    # its own overrides, not that the ambient environment is clean.
    for var in ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    executor = ClaudeCodeExecutor()
    ctx = ExecutorContext(ticket_id=1, prompt="do the thing", worktree=tmp_path)

    with patch(
        "asyncio.create_subprocess_exec",
        new=AsyncMock(return_value=_FakeProcess(b"done")),
    ) as create_exec:
        await executor.implement(ctx)

    env = create_exec.call_args.kwargs["env"]
    assert "ANTHROPIC_BASE_URL" not in env
    assert "ANTHROPIC_AUTH_TOKEN" not in env
    assert "ANTHROPIC_API_KEY" not in env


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


def _fake_chat_response(content: str, url: str = "http://localhost:11434/v1/chat/completions") -> httpx.Response:
    return httpx.Response(
        200,
        json={"choices": [{"message": {"content": content}}]},
        request=httpx.Request("POST", url),
    )


@pytest.mark.asyncio
async def test_openai_executor_implement_applies_search_replace_block(tmp_path: Path):
    (tmp_path / "greet.py").write_text("def greet():\n    pass\n", encoding="utf-8")
    executor = OpenAIExecutor(endpoint="http://localhost:11434/v1", model="qwen3-coder")
    ctx = ExecutorContext(ticket_id=2, prompt="do the thing", worktree=tmp_path)

    model_output = (
        "<<<<<<< SEARCH greet.py\n"
        "def greet():\n"
        "    pass\n"
        "=======\n"
        "def greet():\n"
        "    return 'hi'\n"
        ">>>>>>> REPLACE"
    )

    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=_fake_chat_response(model_output))):
        result = await executor.implement(ctx)

    assert result.success is True
    assert (tmp_path / "greet.py").read_text(encoding="utf-8") == "def greet():\n    return 'hi'\n"


@pytest.mark.asyncio
async def test_openai_executor_implement_raises_on_unparseable_output(tmp_path: Path):
    executor = OpenAIExecutor(endpoint="http://localhost:11434/v1", model="qwen3-coder")
    ctx = ExecutorContext(ticket_id=2, prompt="do the thing", worktree=tmp_path)

    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=_fake_chat_response("no edit blocks here"))):
        with pytest.raises(Exception):
            await executor.implement(ctx)


@pytest.mark.asyncio
async def test_openai_executor_generate_returns_message_content():
    executor = OpenAIExecutor(endpoint="http://localhost:11434/v1", model="qwen3-coder")
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=_fake_chat_response("hello"))):
        assert await executor.generate("prompt") == "hello"


@pytest.mark.asyncio
async def test_openai_executor_list_models_parses_openai_shape():
    executor = OpenAIExecutor(endpoint="http://localhost:8000/v1", model="ignored")
    fake_response = httpx.Response(
        200,
        json={"data": [{"id": "model-a"}, {"id": "model-b"}]},
        request=httpx.Request("GET", "http://localhost:8000/v1/models"),
    )
    with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=fake_response)):
        assert await executor.list_models() == ["model-a", "model-b"]


@pytest.mark.asyncio
async def test_openai_executor_health_true_when_list_models_succeeds():
    executor = OpenAIExecutor(endpoint="http://localhost:8000/v1", model="ignored")
    fake_response = httpx.Response(
        200, json={"data": []}, request=httpx.Request("GET", "http://localhost:8000/v1/models")
    )
    with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=fake_response)):
        assert await executor.health() is True


@pytest.mark.asyncio
async def test_openai_executor_health_false_on_http_error():
    executor = OpenAIExecutor(endpoint="http://localhost:8000/v1", model="ignored")
    fake_response = httpx.Response(
        500, json={}, request=httpx.Request("GET", "http://localhost:8000/v1/models")
    )
    with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=fake_response)):
        assert await executor.health() is False


def test_registry_builds_mock_executor():
    executor = build_executor(ExecutorConfig(provider="mock"))
    assert isinstance(executor, MockExecutor)


def test_registry_builds_claude_code_executor():
    executor = build_executor(ExecutorConfig(provider="claude-code", model="opus"))
    assert isinstance(executor, CCE)
    assert executor.model == "opus"


def test_registry_wires_anthropic_env_fields_for_claude_code():
    executor = build_executor(
        ExecutorConfig(
            provider="claude-code",
            model="qwen3-coder",
            endpoint="http://localhost:11434",
            auth_token="local-token",
            api_key="local-key",
        )
    )
    assert executor.anthropic_base_url == "http://localhost:11434"
    assert executor.anthropic_auth_token == "local-token"
    assert executor.anthropic_api_key == "local-key"


def test_registry_rejects_unknown_provider():
    with pytest.raises(UnknownExecutorProvider):
        build_executor(ExecutorConfig(provider="not-a-real-provider"))


def test_registry_openai_requires_endpoint_and_model():
    with pytest.raises(ValueError):
        build_executor(ExecutorConfig(provider="openai"))
