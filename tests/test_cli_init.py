from pathlib import Path

import pytest
from typer.testing import CliRunner

from loom.cli import app
from loom.init import NotAGitRepository, init_repo

runner = CliRunner()


def test_init_repo_creates_expected_layout(tmp_git_repo: Path):
    created = init_repo(tmp_git_repo)
    assert created  # something was created

    ai_dir = tmp_git_repo / ".ai"
    for subdir in ["tickets", "suggestions", "reviews", "prompts", "agents", "logs", "state"]:
        assert (ai_dir / subdir).is_dir()
    assert (ai_dir / "config.yaml").exists()
    assert (ai_dir / "standards.md").exists()
    assert (tmp_git_repo / ".worktrees").is_dir()


def test_init_repo_is_idempotent(tmp_git_repo: Path):
    init_repo(tmp_git_repo)
    second_run = init_repo(tmp_git_repo)
    assert second_run == []


def test_init_repo_rejects_non_git_directory(tmp_path: Path):
    with pytest.raises(NotAGitRepository):
        init_repo(tmp_path)


def test_cli_init_command(tmp_git_repo: Path, monkeypatch):
    monkeypatch.chdir(tmp_git_repo)
    result = runner.invoke(app, ["init"])
    assert result.exit_code == 0
    assert (tmp_git_repo / ".ai" / "config.yaml").exists()


def test_cli_status_before_init_fails(tmp_git_repo: Path, monkeypatch):
    monkeypatch.chdir(tmp_git_repo)
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 1


def test_cli_plan_and_run_with_mock_executor(tmp_git_repo: Path, monkeypatch):
    monkeypatch.chdir(tmp_git_repo)
    runner.invoke(app, ["init"])

    spec_file = tmp_git_repo / "spec.md"
    spec_file.write_text("Build a small feature.", encoding="utf-8")

    plan_result = runner.invoke(app, ["plan", str(spec_file)])
    assert plan_result.exit_code == 0, plan_result.output
    assert "Created 2 ticket(s)" in plan_result.output

    run_result = runner.invoke(app, ["run"])
    assert run_result.exit_code == 0, run_result.output

    status_result = runner.invoke(app, ["status"])
    assert status_result.exit_code == 0
    assert "Done" in status_result.output
