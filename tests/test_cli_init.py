from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from loom.cli import app
from loom.executors.base import ExecutorProcessError
from loom.executors.file_edit import EditApplyError
from loom.executors.parsing import MissingStructuredOutput
from loom.init import NotAGitRepository, init_repo

runner = CliRunner()


def test_init_repo_creates_expected_layout(tmp_git_repo: Path):
    created = init_repo(tmp_git_repo)
    assert created  # something was created

    loom_dir = tmp_git_repo / ".loom"
    for subdir in ["tickets", "suggestions", "reviews", "prompts", "agents", "logs", "state"]:
        assert (loom_dir / subdir).is_dir()
    assert (loom_dir / "config.yaml").exists()
    assert (loom_dir / "standards.md").exists()
    assert (loom_dir / "permissions.yaml").exists()
    assert (loom_dir / "prompt_patterns.yaml").exists()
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
    result = runner.invoke(app, ["init"], input="n\n")
    assert result.exit_code == 0, result.output
    assert (tmp_git_repo / ".loom" / "config.yaml").exists()


def test_cli_init_declining_gitignore_prompt_leaves_it_untouched(tmp_git_repo: Path, monkeypatch):
    monkeypatch.chdir(tmp_git_repo)
    result = runner.invoke(app, ["init"], input="n\n")
    assert result.exit_code == 0, result.output
    assert not (tmp_git_repo / ".gitignore").exists()


def test_cli_init_accepting_gitignore_prompt_writes_entries(tmp_git_repo: Path, monkeypatch):
    monkeypatch.chdir(tmp_git_repo)
    result = runner.invoke(app, ["init"], input="y\n")
    assert result.exit_code == 0, result.output
    gitignore = (tmp_git_repo / ".gitignore").read_text(encoding="utf-8")
    assert ".worktrees/" in gitignore
    assert ".loom/state/" in gitignore
    assert ".loom/logs/" in gitignore
    assert ".loom/config_secret.yaml" in gitignore


def test_cli_init_prompts_for_git_init_when_not_a_repo(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init"], input="y\nn\n")
    assert result.exit_code == 0, result.output
    assert (tmp_path / ".git").exists()
    assert (tmp_path / ".loom" / "config.yaml").exists()


def test_cli_init_declining_git_init_aborts(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init"], input="n\n")
    assert result.exit_code == 1
    assert not (tmp_path / ".loom").exists()


def test_cli_status_before_init_fails(tmp_git_repo: Path, monkeypatch):
    monkeypatch.chdir(tmp_git_repo)
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 1


def test_cli_plan_and_work_with_mock_executor(tmp_git_repo: Path, monkeypatch):
    monkeypatch.chdir(tmp_git_repo)
    runner.invoke(app, ["init"], input="n\n")

    spec_file = tmp_git_repo / "spec.md"
    spec_file.write_text("Build a small feature.", encoding="utf-8")

    plan_result = runner.invoke(app, ["plan", str(spec_file)])
    assert plan_result.exit_code == 0, plan_result.output
    assert "Created 2 ticket(s)" in plan_result.output

    work_result = runner.invoke(app, ["work"])
    assert work_result.exit_code == 0, work_result.output

    status_result = runner.invoke(app, ["status"])
    assert status_result.exit_code == 0
    assert "Done" in status_result.output


def test_cli_plan_logs_executor_calls_by_default(tmp_git_repo: Path, monkeypatch):
    monkeypatch.chdir(tmp_git_repo)
    runner.invoke(app, ["init"], input="n\n")

    spec_file = tmp_git_repo / "spec.md"
    spec_file.write_text("Build a small feature.", encoding="utf-8")
    runner.invoke(app, ["plan", str(spec_file)])

    log_path = tmp_git_repo / ".loom" / "logs" / "executor_calls.jsonl"
    assert log_path.exists()
    assert '"verb": "plan"' in log_path.read_text(encoding="utf-8")


def test_cli_plan_no_log_flag_suppresses_logging(tmp_git_repo: Path, monkeypatch):
    monkeypatch.chdir(tmp_git_repo)
    runner.invoke(app, ["init"], input="n\n")

    spec_file = tmp_git_repo / "spec.md"
    spec_file.write_text("Build a small feature.", encoding="utf-8")
    result = runner.invoke(app, ["plan", str(spec_file), "--no-log"])

    assert result.exit_code == 0, result.output
    assert not (tmp_git_repo / ".loom" / "logs" / "executor_calls.jsonl").exists()


def test_cli_answer_no_pending_prompt_fails(tmp_git_repo: Path, monkeypatch):
    monkeypatch.chdir(tmp_git_repo)
    runner.invoke(app, ["init"], input="n\n")

    result = runner.invoke(app, ["answer", "1", "yes"])
    assert result.exit_code == 1
    assert "no pending prompt" in result.output.lower()


def test_cli_plan_with_missing_spec_file_fails_cleanly(tmp_git_repo: Path, monkeypatch):
    monkeypatch.chdir(tmp_git_repo)
    runner.invoke(app, ["init"], input="n\n")

    result = runner.invoke(app, ["plan", "does-not-exist.md"])

    assert result.exit_code == 1
    assert "Traceback" not in result.output
    assert "FileNotFoundError" in result.output


def _plan_with_patched_planner_error(tmp_git_repo: Path, monkeypatch, exc: Exception):
    monkeypatch.chdir(tmp_git_repo)
    runner.invoke(app, ["init"], input="n\n")
    spec_file = tmp_git_repo / "spec.md"
    spec_file.write_text("Build a small feature.", encoding="utf-8")

    with patch("loom.cli.Planner.plan_from_spec", side_effect=exc):
        return runner.invoke(app, ["plan", str(spec_file)])


def test_cli_plan_shows_friendly_message_for_missing_structured_output(
    tmp_git_repo: Path, monkeypatch
):
    result = _plan_with_patched_planner_error(
        tmp_git_repo, monkeypatch, MissingStructuredOutput("no fenced yaml block found")
    )

    assert result.exit_code == 1
    assert "MissingStructuredOutput" not in result.output
    assert "loom plan did not get a response in the expected format" in result.output
    assert "executor_calls.jsonl" in result.output


def test_cli_plan_shows_friendly_message_for_executor_process_error(
    tmp_git_repo: Path, monkeypatch
):
    exc = ExecutorProcessError(
        "'claude' exited with code 1: Error: invalid model", returncode=1, stderr="Error: invalid model"
    )
    result = _plan_with_patched_planner_error(tmp_git_repo, monkeypatch, exc)

    assert result.exit_code == 1
    assert "ExecutorProcessError" not in result.output
    assert "exit code 1" in result.output
    assert "Error: invalid model" in result.output


def test_cli_plan_shows_friendly_message_for_edit_apply_error(tmp_git_repo: Path, monkeypatch):
    result = _plan_with_patched_planner_error(
        tmp_git_repo, monkeypatch, EditApplyError("No SEARCH/REPLACE blocks found")
    )

    assert result.exit_code == 1
    assert "EditApplyError" not in result.output
    assert "file-edit response couldn't be applied" in result.output
    assert "executor_calls.jsonl" in result.output


def test_cli_plan_unknown_exception_falls_back_to_raw_message(tmp_git_repo: Path, monkeypatch):
    result = _plan_with_patched_planner_error(tmp_git_repo, monkeypatch, RuntimeError("something odd"))

    assert result.exit_code == 1
    assert "RuntimeError: something odd" in result.output


def test_cli_configure_with_corrupt_config_yaml_fails_cleanly(tmp_git_repo: Path, monkeypatch):
    monkeypatch.chdir(tmp_git_repo)
    runner.invoke(app, ["init"], input="n\n")
    (tmp_git_repo / ".loom" / "config.yaml").write_text(": not valid yaml : :", encoding="utf-8")

    result = runner.invoke(app, ["configure"], input="\n" * 20)

    assert result.exit_code == 1
    assert "Traceback" not in result.output


def test_cli_answer_writes_mailbox_and_status_shows_prompt(tmp_git_repo: Path, monkeypatch):
    monkeypatch.chdir(tmp_git_repo)
    runner.invoke(app, ["init"], input="n\n")

    from loom.scheduler import mailbox
    from loom.tickets.model import Status, Ticket
    from loom.tickets.store import TicketStore

    store = TicketStore(tmp_git_repo / ".loom" / "tickets")
    store.save(Ticket(id=1, title="Waiting ticket", status=Status.AWAITING_INPUT))
    mailbox.write_prompt(tmp_git_repo / ".loom" / "state", 1, "Allow this edit?")

    status_result = runner.invoke(app, ["status"])
    assert "Awaiting input" in status_result.output
    assert "Allow this edit?" in status_result.output

    answer_result = runner.invoke(app, ["answer", "1", "yes"])
    assert answer_result.exit_code == 0, answer_result.output
    assert mailbox.read_answer(tmp_git_repo / ".loom" / "state", 1) == "yes"
