from pathlib import Path

from typer.testing import CliRunner

from loom.cli import app
from loom.config import LoomConfig

runner = CliRunner()

# Answers for the 11 prompts in config_template.yml, in order:
# provider, model, endpoint, api_key, auth_token, autonomous.enabled,
# max_generated_tickets, max_active_worktrees, max_parallel_agents,
# max_review_iterations, max_dependency_depth
ANSWERS = "claude-code\nopus\n\n\n\ny\n30\n\n\n\n\n"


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

    # Second run: accept every default by pressing enter for all 11 prompts.
    second = runner.invoke(app, ["configure"], input="\n" * 11)
    assert second.exit_code == 0, second.output
    assert "[claude-code]" in second.output
    assert "[opus]" in second.output
    assert "[30]" in second.output

    config = LoomConfig.load(tmp_git_repo / ".loom" / "config.yaml")
    assert config.executor.provider == "claude-code"
    assert config.executor.model == "opus"
    assert config.autonomous.max_generated_tickets == 30
