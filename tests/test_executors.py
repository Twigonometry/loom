import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from loom.config import ExecutorConfig
from loom.executors.base import ExecutorContext, ExecutorProcessError
from loom.executors.claude_code import ClaudeCodeExecutor
from loom.executors.openai_compatible import OpenAIExecutor
from loom.executors.parsing import MissingStructuredOutput, extract_tickets_list, extract_yaml_block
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


def test_extract_yaml_block_missing_error_includes_raw_output():
    with pytest.raises(MissingStructuredOutput, match="the model actually said this"):
        extract_yaml_block("the model actually said this instead of a yaml block")


def test_extract_yaml_block_invalid_yaml_error_includes_raw_output():
    text = "```yaml\nkey: [unclosed\n```"
    with pytest.raises(MissingStructuredOutput, match="unclosed"):
        extract_yaml_block(text)


def test_extract_yaml_block_truncates_very_long_output():
    from loom.executors.parsing import _PREVIEW_LIMIT

    with pytest.raises(MissingStructuredOutput, match="truncated"):
        extract_yaml_block("x" * (_PREVIEW_LIMIT + 500))


def test_extract_tickets_list_from_normal_dict():
    assert extract_tickets_list({"tickets": [{"title": "A"}]}) == [{"title": "A"}]


def test_extract_tickets_list_handles_null_tickets_key():
    # `tickets:` with no value parses to {"tickets": None} — the key exists,
    # so dict.get("tickets", []) would return None instead of the default.
    # This is the exact shape that crashed `len(drafts)` in Planner.
    assert extract_tickets_list({"tickets": None}) == []


def test_extract_tickets_list_handles_missing_tickets_key():
    assert extract_tickets_list({}) == []


def test_extract_tickets_list_handles_bare_list_output():
    assert extract_tickets_list([{"title": "A"}]) == [{"title": "A"}]


def test_extract_tickets_list_handles_none_parsed():
    assert extract_tickets_list(None) == []


def test_extract_tickets_list_raises_on_non_list_tickets():
    with pytest.raises(MissingStructuredOutput):
        extract_tickets_list({"tickets": "not a list"})


class _FakeProcess:
    def __init__(self, stdout: bytes, returncode: int = 0, stderr: bytes = b""):
        self._stdout = stdout
        self._stderr = stderr
        self.returncode = returncode

    async def communicate(self):
        return self._stdout, self._stderr


@pytest.fixture(autouse=True)
def _resolved_claude_binary(monkeypatch):
    """Every ClaudeCodeExecutor test below spawns a process — pretend
    `claude` resolves to a real path so tests don't depend on it actually
    being installed on whatever machine runs the suite. Tests specifically
    covering the "not found" case override this locally."""
    monkeypatch.setattr(
        "loom.executors.claude_code.shutil.which", lambda binary: f"/resolved/{binary}"
    )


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
    assert args[0] == "/resolved/claude"
    assert "-p" in args


@pytest.mark.asyncio
async def test_claude_code_executor_raises_clear_error_when_binary_missing(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("loom.executors.claude_code.shutil.which", lambda binary: None)
    executor = ClaudeCodeExecutor()
    ctx = ExecutorContext(ticket_id=1, prompt="do the thing", worktree=tmp_path)

    with pytest.raises(FileNotFoundError, match="not found on PATH"):
        await executor.implement(ctx)


@pytest.mark.asyncio
async def test_claude_code_executor_passes_anthropic_env_vars(tmp_path: Path):
    executor = ClaudeCodeExecutor(
        model="qwen3-coder:30b",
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
    assert env["ANTHROPIC_MODEL"] == "qwen3-coder:30b"


@pytest.mark.asyncio
async def test_claude_code_executor_model_sets_both_flag_and_env_var(tmp_path: Path):
    # --model alone isn't honored against a custom ANTHROPIC_BASE_URL — Claude
    # Code validates it against its own known model catalog and silently
    # falls back to its internal default for an unrecognized (e.g. local)
    # model name. ANTHROPIC_MODEL is the actual passthrough that reaches a
    # custom endpoint, so both need to carry the configured model.
    executor = ClaudeCodeExecutor(model="qwen3-coder:30b")
    ctx = ExecutorContext(ticket_id=1, prompt="do the thing", worktree=tmp_path)

    with patch(
        "asyncio.create_subprocess_exec",
        new=AsyncMock(return_value=_FakeProcess(b"done")),
    ) as create_exec:
        await executor.implement(ctx)

    args = create_exec.call_args.args
    env = create_exec.call_args.kwargs["env"]
    assert "--model" in args
    assert args[args.index("--model") + 1] == "qwen3-coder:30b"
    assert env["ANTHROPIC_MODEL"] == "qwen3-coder:30b"


@pytest.mark.asyncio
async def test_claude_code_executor_omits_anthropic_env_vars_when_unset(tmp_path: Path, monkeypatch):
    # This process may itself be running inside a Claude Code session with
    # these already set — clear them so the test verifies Loom doesn't add
    # its own overrides, not that the ambient environment is clean.
    for var in ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL"):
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
    assert "ANTHROPIC_MODEL" not in env


@pytest.mark.asyncio
async def test_claude_code_executor_autonomous_writes_settings_and_passes_flag(tmp_path: Path):
    executor = ClaudeCodeExecutor(autonomous=True)
    ctx = ExecutorContext(ticket_id=1, prompt="do the thing", worktree=tmp_path)

    with patch(
        "asyncio.create_subprocess_exec",
        new=AsyncMock(return_value=_FakeProcess(b"done")),
    ) as create_exec:
        await executor.implement(ctx)

    args = create_exec.call_args.args
    assert "--permission-mode" in args
    assert args[args.index("--permission-mode") + 1] == "acceptEdits"

    settings_path = tmp_path / ".claude" / "settings.json"
    assert settings_path.exists()
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    assert settings["permissions"]["defaultMode"] == "acceptEdits"
    assert any(p.startswith("Edit(") for p in settings["permissions"]["allow"])


@pytest.mark.asyncio
async def test_claude_code_executor_non_autonomous_skips_settings_and_flag(tmp_path: Path):
    executor = ClaudeCodeExecutor(autonomous=False)
    ctx = ExecutorContext(ticket_id=1, prompt="do the thing", worktree=tmp_path)

    with patch(
        "asyncio.create_subprocess_exec",
        new=AsyncMock(return_value=_FakeProcess(b"done")),
    ) as create_exec:
        await executor.implement(ctx)

    args = create_exec.call_args.args
    assert "--permission-mode" not in args
    assert not (tmp_path / ".claude" / "settings.json").exists()


@pytest.mark.asyncio
async def test_claude_code_executor_fix_also_applies_autonomous_settings(tmp_path: Path):
    executor = ClaudeCodeExecutor(autonomous=True)
    ctx = ExecutorContext(ticket_id=1, prompt="fix the thing", worktree=tmp_path)

    with patch(
        "asyncio.create_subprocess_exec",
        new=AsyncMock(return_value=_FakeProcess(b"done")),
    ) as create_exec:
        await executor.fix(ctx)

    assert "--permission-mode" in create_exec.call_args.args
    assert (tmp_path / ".claude" / "settings.json").exists()


@pytest.mark.asyncio
async def test_claude_code_executor_plan_ignores_autonomous_settings(tmp_path: Path):
    # plan() runs at the repo root, not a ticket worktree — must never write
    # a .claude/settings.json there or alter its permission mode.
    executor = ClaudeCodeExecutor(autonomous=True)
    ctx = ExecutorContext(ticket_id=0, prompt="```yaml\ntickets: []\n```", worktree=tmp_path)

    with patch(
        "asyncio.create_subprocess_exec",
        new=AsyncMock(return_value=_FakeProcess(b"```yaml\ntickets: []\n```")),
    ) as create_exec:
        await executor.plan(ctx)

    assert "--permission-mode" not in create_exec.call_args.args
    assert not (tmp_path / ".claude" / "settings.json").exists()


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
async def test_claude_code_executor_plan_raises_process_error_before_parsing(tmp_path: Path):
    executor = ClaudeCodeExecutor()
    ctx = ExecutorContext(ticket_id=1, prompt="plan this", worktree=tmp_path)
    # Deliberately garbage/non-yaml stdout — if the exit-code check didn't
    # run first, this would raise MissingStructuredOutput instead, hiding
    # the real problem (auth failure, bad model name, etc).
    fake = _FakeProcess(b"not yaml at all", returncode=1, stderr=b"Error: invalid model 'bogus'")

    with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
        with pytest.raises(ExecutorProcessError) as exc_info:
            await executor.plan(ctx)

    assert exc_info.value.returncode == 1
    assert "invalid model" in str(exc_info.value)
    assert exc_info.value.stderr == "Error: invalid model 'bogus'"


@pytest.mark.asyncio
async def test_claude_code_executor_review_raises_process_error_before_parsing(tmp_path: Path):
    executor = ClaudeCodeExecutor()
    ctx = ExecutorContext(ticket_id=1, prompt="review this", worktree=tmp_path)
    fake = _FakeProcess(b"", returncode=1, stderr=b"Error: rate limited")

    with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
        with pytest.raises(ExecutorProcessError, match="rate limited"):
            await executor.review(ctx)


@pytest.mark.asyncio
async def test_claude_code_executor_implement_raises_process_error_instead_of_silent_failure(
    tmp_path: Path,
):
    # Before this fix: a failed process returned ImplementResult(success=False)
    # that nobody ever checked (Worker.implement doesn't inspect .success),
    # so the ticket silently proceeded as if implementation had worked.
    executor = ClaudeCodeExecutor()
    ctx = ExecutorContext(ticket_id=1, prompt="implement this", worktree=tmp_path)
    fake = _FakeProcess(b"", returncode=1, stderr=b"Error: authentication failed")

    with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
        with pytest.raises(ExecutorProcessError, match="authentication failed"):
            await executor.implement(ctx)


@pytest.mark.asyncio
async def test_claude_code_executor_plan_still_raises_missing_structured_output_on_success(
    tmp_path: Path,
):
    # Regression guard: the exit-code check must not swallow real parsing
    # failures when the process actually succeeded (returncode 0).
    executor = ClaudeCodeExecutor()
    ctx = ExecutorContext(ticket_id=1, prompt="plan this", worktree=tmp_path)
    fake = _FakeProcess(b"no fenced yaml block here", returncode=0)

    with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
        with pytest.raises(MissingStructuredOutput):
            await executor.plan(ctx)


@pytest.mark.asyncio
async def test_claude_code_executor_process_error_falls_back_to_stdout_when_stderr_empty(
    tmp_path: Path,
):
    executor = ClaudeCodeExecutor()
    ctx = ExecutorContext(ticket_id=1, prompt="plan this", worktree=tmp_path)
    # Some CLIs print their error to stdout rather than stderr.
    fake = _FakeProcess(b"fatal: could not connect", returncode=1, stderr=b"")

    with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
        with pytest.raises(ExecutorProcessError, match="could not connect"):
            await executor.plan(ctx)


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


def test_registry_wraps_in_logging_executor_when_log_path_given(tmp_path: Path):
    from loom.executors.logging_executor import LoggingExecutor

    executor = build_executor(ExecutorConfig(provider="mock"), log_path=tmp_path / "calls.jsonl")
    assert isinstance(executor, LoggingExecutor)
    assert isinstance(executor.inner, MockExecutor)


def test_registry_does_not_wrap_when_log_path_omitted():
    from loom.executors.logging_executor import LoggingExecutor

    executor = build_executor(ExecutorConfig(provider="mock"))
    assert not isinstance(executor, LoggingExecutor)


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
    assert executor.model == "qwen3-coder"
    assert executor.anthropic_base_url == "http://localhost:11434"
    assert executor.anthropic_auth_token == "local-token"
    assert executor.anthropic_api_key == "local-key"


def test_registry_claude_code_defaults_to_non_autonomous():
    executor = build_executor(ExecutorConfig(provider="claude-code", model="opus"))
    assert executor.autonomous is False


def test_registry_claude_code_defaults_to_non_interactive_without_state_dir():
    executor = build_executor(ExecutorConfig(provider="claude-code", model="opus"))
    assert executor.interactive is False
    assert executor.state_dir is None


def test_registry_claude_code_enables_interactive_when_state_dir_given(tmp_path: Path):
    executor = build_executor(
        ExecutorConfig(provider="claude-code", model="opus"),
        state_dir=tmp_path / "state",
        prompt_patterns_path=tmp_path / "prompt_patterns.yaml",
    )
    assert executor.interactive is True
    assert executor.state_dir == tmp_path / "state"
    assert executor.prompt_patterns_path == tmp_path / "prompt_patterns.yaml"


class _FakePtyForClaudeCode:
    """Local, minimal fake — deliberately not shared with
    test_interactive_session.py's FakePty, keeping this file self-contained."""

    def __init__(self, chunks: list[str], exit_code: int = 0):
        self._chunks = list(chunks)
        self._final_exit_code = exit_code
        self.exit_code = None
        self.written: list[str] = []

    def read(self, size: int = 4096) -> str:
        return self._chunks.pop(0) if self._chunks else ""

    def write(self, data: str) -> None:
        self.written.append(data)

    def is_alive(self) -> bool:
        if self._chunks:
            return True
        self.exit_code = self._final_exit_code
        return False


@pytest.mark.asyncio
async def test_claude_code_executor_interactive_routes_through_pty_session(tmp_path: Path):
    fake_pty = _FakePtyForClaudeCode(chunks=["implemented, no prompts\n"], exit_code=0)
    executor = ClaudeCodeExecutor(interactive=True, state_dir=tmp_path / "state")
    ctx = ExecutorContext(ticket_id=1, prompt="do the thing", worktree=tmp_path)

    with patch("loom.executors.pty_session.PtySession", return_value=fake_pty) as ctor:
        result = await executor.implement(ctx)

    assert ctor.called
    assert result.success is True
    assert result.raw_output == "implemented, no prompts\n"


@pytest.mark.asyncio
async def test_claude_code_executor_interactive_raises_process_error_on_nonzero_exit(tmp_path: Path):
    fake_pty = _FakePtyForClaudeCode(chunks=["Error: something went wrong\n"], exit_code=1)
    executor = ClaudeCodeExecutor(interactive=True, state_dir=tmp_path / "state")
    ctx = ExecutorContext(ticket_id=1, prompt="do the thing", worktree=tmp_path)

    with patch("loom.executors.pty_session.PtySession", return_value=fake_pty):
        with pytest.raises(ExecutorProcessError, match="something went wrong"):
            await executor.implement(ctx)


@pytest.mark.asyncio
async def test_claude_code_executor_non_interactive_never_touches_pty_session(tmp_path: Path):
    executor = ClaudeCodeExecutor(interactive=False)
    ctx = ExecutorContext(ticket_id=1, prompt="do the thing", worktree=tmp_path)

    with patch(
        "asyncio.create_subprocess_exec", new=AsyncMock(return_value=_FakeProcess(b"done"))
    ), patch("loom.executors.pty_session.PtySession") as ctor:
        await executor.implement(ctx)

    ctor.assert_not_called()


def test_registry_wires_autonomous_and_permissions_for_claude_code(tmp_path: Path):
    from loom.config import AutonomousConfig
    from loom.permissions import DEFAULT_PERMISSIONS

    permissions_path = tmp_path / "permissions.yaml"  # doesn't exist -> falls back to default
    executor = build_executor(
        ExecutorConfig(provider="claude-code", model="opus"),
        autonomous=AutonomousConfig(enabled=True),
        permissions_path=permissions_path,
    )
    assert executor.autonomous is True
    assert executor.permissions == DEFAULT_PERMISSIONS


def test_registry_ignores_autonomous_flag_for_non_claude_providers():
    from loom.config import AutonomousConfig

    executor = build_executor(ExecutorConfig(provider="mock"), autonomous=AutonomousConfig(enabled=True))
    assert isinstance(executor, MockExecutor)


def test_registry_rejects_unknown_provider():
    with pytest.raises(UnknownExecutorProvider):
        build_executor(ExecutorConfig(provider="not-a-real-provider"))


def test_registry_openai_requires_endpoint_and_model():
    with pytest.raises(ValueError):
        build_executor(ExecutorConfig(provider="openai"))
