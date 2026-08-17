"""`loom init`: scaffold the .loom/ directory layout inside an existing git repo.

Never creates anything outside .loom/ and .worktrees/.
"""

from __future__ import annotations

from pathlib import Path

from loom.config import LoomConfig
from loom.executors.interactive_session import default_prompt_patterns_yaml
from loom.permissions import default_permissions_yaml

LOOM_SUBDIRS = ["tickets", "suggestions", "reviews", "prompts", "agents", "logs", "state"]

DEFAULT_GITIGNORE_ENTRIES = [
    ".worktrees/",
    ".loom/state/",
    ".loom/logs/",
    ".loom/config_secret.yaml",
]


class NotAGitRepository(Exception):
    pass


def init_repo(repo_root: Path) -> list[Path]:
    if not (repo_root / ".git").exists():
        raise NotAGitRepository(
            f"{repo_root} is not a git repository (no .git directory found). "
            "Run 'git init' first."
        )

    created: list[Path] = []
    loom_dir = repo_root / ".loom"
    for subdir in LOOM_SUBDIRS:
        path = loom_dir / subdir
        if not path.exists():
            path.mkdir(parents=True)
            created.append(path)

    worktrees_dir = repo_root / ".worktrees"
    if not worktrees_dir.exists():
        worktrees_dir.mkdir(parents=True)
        created.append(worktrees_dir)

    config_path = loom_dir / "config.yaml"
    if not config_path.exists():
        LoomConfig().save(config_path)
        created.append(config_path)

    standards_path = loom_dir / "standards.md"
    if not standards_path.exists():
        standards_path.write_text(
            "# Coding Standards\n\n(Add your project's coding standards here.)\n",
            encoding="utf-8",
        )
        created.append(standards_path)

    permissions_path = loom_dir / "permissions.yaml"
    if not permissions_path.exists():
        permissions_path.write_text(default_permissions_yaml(), encoding="utf-8")
        created.append(permissions_path)

    prompt_patterns_path = loom_dir / "prompt_patterns.yaml"
    if not prompt_patterns_path.exists():
        prompt_patterns_path.write_text(default_prompt_patterns_yaml(), encoding="utf-8")
        created.append(prompt_patterns_path)

    return created


def ensure_gitignore_entries(
    repo_root: Path, entries: list[str] = DEFAULT_GITIGNORE_ENTRIES
) -> list[str]:
    """Append any of `entries` missing from the repo's .gitignore. Idempotent —
    returns only the entries that were newly added."""
    gitignore_path = repo_root / ".gitignore"
    file_has_content = gitignore_path.exists() and gitignore_path.stat().st_size > 0
    existing_lines = set()
    if gitignore_path.exists():
        existing_lines = {line.strip() for line in gitignore_path.read_text(encoding="utf-8").splitlines()}

    missing = [entry for entry in entries if entry not in existing_lines]
    if not missing:
        return []

    with gitignore_path.open("a", encoding="utf-8") as fh:
        if file_has_content:
            fh.write("\n")
        fh.write("\n".join(missing) + "\n")

    return missing
