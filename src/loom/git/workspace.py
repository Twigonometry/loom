"""GitWorkspace: controlled git operations for worktree-isolated ticket work.

Only ever shells out to an allow-listed set of git subcommands. Agents never
get direct git access; everything goes through this class, and this class
never issues `push`, `push --force`, `branch -D`, `reset --hard`, or remote
mutations of any kind.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

ALLOWED_SUBCOMMANDS = {
    "init", "worktree", "add", "commit", "diff", "status",
    "rev-parse", "log", "show",
}


class DisallowedGitOperation(Exception):
    pass


@dataclass
class WorktreeInfo:
    ticket_id: int
    path: Path
    branch: str
    base_branch: str


class GitWorkspace:
    def __init__(self, repo_root: Path, worktrees_dir: Path | None = None):
        self.repo_root = repo_root
        self.worktrees_dir = worktrees_dir or (repo_root / ".worktrees")
        self.worktrees_dir.mkdir(parents=True, exist_ok=True)

    def _run(self, args: list[str], cwd: Path) -> subprocess.CompletedProcess:
        subcommand = args[0]
        if subcommand not in ALLOWED_SUBCOMMANDS:
            raise DisallowedGitOperation(
                f"git subcommand '{subcommand}' is not in the allow-list"
            )
        return subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, text=True, check=True,
        )

    def current_branch(self) -> str:
        result = self._run(["rev-parse", "--abbrev-ref", "HEAD"], cwd=self.repo_root)
        return result.stdout.strip()

    def worktree_path(self, ticket_id: int) -> Path:
        return self.worktrees_dir / f"ticket-{ticket_id}"

    def create_worktree(
        self, ticket_id: int, slug: str, base_branch: str | None = None
    ) -> WorktreeInfo:
        base_branch = base_branch or self.current_branch()
        branch = f"ticket/{ticket_id}-{slug}"
        path = self.worktree_path(ticket_id)
        self._run(
            ["worktree", "add", str(path), "-b", branch, base_branch],
            cwd=self.repo_root,
        )
        return WorktreeInfo(
            ticket_id=ticket_id, path=path, branch=branch, base_branch=base_branch
        )

    def remove_worktree(self, ticket_id: int) -> None:
        path = self.worktree_path(ticket_id)
        self._run(["worktree", "remove", str(path), "--force"], cwd=self.repo_root)

    def has_changes(self, worktree: Path) -> bool:
        result = self._run(["status", "--porcelain"], cwd=worktree)
        return bool(result.stdout.strip())

    def commit_all(self, worktree: Path, message: str) -> bool:
        if not self.has_changes(worktree):
            return False
        self._run(["add", "-A"], cwd=worktree)
        self._run(["commit", "-m", message], cwd=worktree)
        return True

    def diff(self, worktree: Path, base_branch: str) -> str:
        result = self._run(["diff", f"{base_branch}...HEAD"], cwd=worktree)
        return result.stdout
