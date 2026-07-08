from pathlib import Path

import pytest

from loom.git.workspace import DisallowedGitOperation, GitWorkspace


def test_create_worktree_creates_branch_and_path(tmp_git_repo: Path):
    ws = GitWorkspace(tmp_git_repo)
    info = ws.create_worktree(ticket_id=1, slug="oauth-refresh")

    assert info.branch == "ticket/1-oauth-refresh"
    assert info.path == tmp_git_repo / ".worktrees" / "ticket-1"
    assert info.path.exists()
    assert (info.path / "README.md").exists()


def test_commit_all_commits_new_file(tmp_git_repo: Path):
    ws = GitWorkspace(tmp_git_repo)
    info = ws.create_worktree(ticket_id=2, slug="add-file")

    (info.path / "new_file.txt").write_text("hello\n", encoding="utf-8")
    committed = ws.commit_all(info.path, "add new_file.txt")

    assert committed is True
    assert ws.has_changes(info.path) is False


def test_commit_all_no_changes_returns_false(tmp_git_repo: Path):
    ws = GitWorkspace(tmp_git_repo)
    info = ws.create_worktree(ticket_id=3, slug="no-op")

    committed = ws.commit_all(info.path, "nothing to commit")
    assert committed is False


def test_diff_reflects_committed_changes(tmp_git_repo: Path):
    ws = GitWorkspace(tmp_git_repo)
    info = ws.create_worktree(ticket_id=4, slug="diff-check")

    (info.path / "new_file.txt").write_text("hello\n", encoding="utf-8")
    ws.commit_all(info.path, "add new_file.txt")

    diff = ws.diff(info.path, info.base_branch)
    assert "new_file.txt" in diff
    assert "+hello" in diff


def test_disallowed_subcommand_raises(tmp_git_repo: Path):
    ws = GitWorkspace(tmp_git_repo)
    with pytest.raises(DisallowedGitOperation):
        ws._run(["push", "origin", "main"], cwd=tmp_git_repo)
