from pathlib import Path

from typer.testing import CliRunner

from loom.cli import app
from loom.config import LoomConfig

runner = CliRunner()

# Answers for the 12 prompts in config_template.yml, in order:
# provider, model, endpoint, api_key, auth_token, autonomous.enabled,
# max_generated_tickets, max_active_worktrees, max_parallel_agents,
# max_review_iterations, max_dependency_depth, logging.log_executor_calls
ANSWERS = "claude-code\nopus\n\n\n\ny\n30\n\n\n\n\n\n"


def _init(tmp_git_repo: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_git_repo)
    runner.invoke(app, ["init"], input="n\n")


def test_configure_writes_answers_and_defaults(tmp_git_repo: Path, monkeypatch):
    _init(tmp_git_repo, monkeypatch)

    result = runner.invoke(app, ["configure"], input=ANSWERS)
    assert result.exit_code == 0, result.output

    config = LoomConfig.load(tmp_git_repo / ".loom" / "config.yaml")
    assert config.executor.provider == "claude-code"
    assert config.executor.model == "opus"
    assert config.executor.endpoint is None
    assert config.executor.api_key is None
    assert config.autonomous.enabled is True
    assert config.autonomous.max_generated_tickets == 30
    assert config.autonomous.max_active_worktrees == 4
    assert config.autonomous.max_parallel_agents == 4
    assert config.autonomous.max_review_iterations == 3
    assert config.autonomous.max_dependency_depth == 4


def test_configure_prompts_show_bracketed_defaults(tmp_git_repo: Path, monkeypatch):
    _init(tmp_git_repo, monkeypatch)

    result = runner.invoke(app, ["configure"], input=ANSWERS)
    assert "[mock]" in result.output
    assert "[False]" in result.output
    assert "[20]" in result.output


def test_configure_reruns_using_previous_answers_as_new_defaults(tmp_git_repo: Path, monkeypatch):
    _init(tmp_git_repo, monkeypatch)
    runner.invoke(app, ["configure"], input=ANSWERS)

    # Second run: accept every default by pressing enter for all 12 prompts.
    second = runner.invoke(app, ["configure"], input="\n" * 12)
    assert second.exit_code == 0, second.output
    assert "[claude-code]" in second.output
    assert "[opus]" in second.output
    assert "[30]" in second.output

    config = LoomConfig.load(tmp_git_repo / ".loom" / "config.yaml")
    assert config.executor.provider == "claude-code"
    assert config.executor.model == "opus"
    assert config.autonomous.max_generated_tickets == 30


def test_configure_mock_provider_skips_executor_specific_prompts(tmp_git_repo: Path, monkeypatch):
    _init(tmp_git_repo, monkeypatch)

    # Only 8 prompts for mock: provider + the 6 autonomous fields + logging —
    # model/endpoint/api_key/auth_token are all irrelevant to mock and skipped.
    result = runner.invoke(app, ["configure"], input="mock\n" + "\n" * 7)

    assert result.exit_code == 0, result.output
    assert "Model name" not in result.output
    assert "Endpoint URL" not in result.output
    assert "API key" not in result.output
    assert "Auth token" not in result.output

    config = LoomConfig.load_from_repo(tmp_git_repo)
    assert config.executor.provider == "mock"
    assert config.executor.model is None


def test_configure_auth_token_only_prompted_for_claude_code(tmp_git_repo: Path, monkeypatch):
    _init(tmp_git_repo, monkeypatch)

    # openai needs model/endpoint/api_key but not auth_token (claude-code only).
    answers = "openai\ngpt-4\nhttp://example.com/v1\nsk-test123\n" + "\n" * 7
    result = runner.invoke(app, ["configure"], input=answers)

    assert result.exit_code == 0, result.output
    assert "Auth token" not in result.output

    config = LoomConfig.load_from_repo(tmp_git_repo)
    assert config.executor.provider == "openai"
    assert config.executor.model == "gpt-4"
    assert config.executor.auth_token is None


def test_configure_secret_values_are_split_into_gitignored_file(tmp_git_repo: Path, monkeypatch):
    _init(tmp_git_repo, monkeypatch)

    answers = "openai\ngpt-4\nhttp://example.com/v1\nsk-super-secret\n" + "\n" * 7
    result = runner.invoke(app, ["configure"], input=answers)
    assert result.exit_code == 0, result.output

    config_text = (tmp_git_repo / ".loom" / "config.yaml").read_text(encoding="utf-8")
    assert "sk-super-secret" not in config_text

    secret_path = tmp_git_repo / ".loom" / "config_secret.yaml"
    assert secret_path.exists()
    assert "sk-super-secret" in secret_path.read_text(encoding="utf-8")

    # But it's still visible through the merged, application-facing load path.
    config = LoomConfig.load_from_repo(tmp_git_repo)
    assert config.executor.api_key == "sk-super-secret"
