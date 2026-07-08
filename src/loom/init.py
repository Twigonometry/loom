"""`loom init`: scaffold the .ai/ directory layout inside an existing git repo.

Never creates anything outside .ai/ and .worktrees/.
"""

from __future__ import annotations

from pathlib import Path

from loom.config import LoomConfig

AI_SUBDIRS = ["tickets", "suggestions", "reviews", "prompts", "agents", "logs", "state"]


class NotAGitRepository(Exception):
    pass


def init_repo(repo_root: Path) -> list[Path]:
    if not (repo_root / ".git").exists():
        raise NotAGitRepository(
            f"{repo_root} is not a git repository (no .git directory found). "
            "Run 'git init' first."
        )

    created: list[Path] = []
    ai_dir = repo_root / ".ai"
    for subdir in AI_SUBDIRS:
        path = ai_dir / subdir
        if not path.exists():
            path.mkdir(parents=True)
            created.append(path)

    worktrees_dir = repo_root / ".worktrees"
    if not worktrees_dir.exists():
        worktrees_dir.mkdir(parents=True)
        created.append(worktrees_dir)

    config_path = ai_dir / "config.yaml"
    if not config_path.exists():
        LoomConfig().save(config_path)
        created.append(config_path)

    standards_path = ai_dir / "standards.md"
    if not standards_path.exists():
        standards_path.write_text(
            "# Coding Standards\n\n(Add your project's coding standards here.)\n",
            encoding="utf-8",
        )
        created.append(standards_path)

    return created
