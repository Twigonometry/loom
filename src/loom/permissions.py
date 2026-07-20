"""User-editable permission allow/deny lists for autonomous mode
(.loom/permissions.yaml), translated into Claude Code's .claude/settings.json
shape before each implement/fix call. Kept in a simplified structure here so
it's easy to read/edit without knowing Claude's exact `Edit(...)`/`Bash(...)`
pattern syntax."""

from __future__ import annotations

from pathlib import Path

import yaml

DEFAULT_PERMISSIONS = {
    "allow": {
        "edit": [
            "**/*.py", "**/*.js", "**/*.ts", "**/*.md", "**/*.json",
            "**/*.yaml", "**/*.yml", "**/*.go", "**/*.rs", "**/*.java", "**/*.rb",
        ],
        "bash": [
            "git status", "git diff *", "git add *", "git commit *",
            "npm test", "npm run build", "pytest*", "python -m pytest*",
        ],
    },
    "deny": {
        "bash": ["rm -rf *", "git push *", "git reset --hard*", "curl *", "wget *"],
        "web_fetch": ["domain:*"],
    },
}


def load_permissions(path: Path) -> dict:
    if not path.exists():
        return DEFAULT_PERMISSIONS
    return yaml.safe_load(path.read_text(encoding="utf-8")) or DEFAULT_PERMISSIONS


def to_claude_settings(permissions: dict) -> dict:
    allow = permissions.get("allow", {})
    deny = permissions.get("deny", {})

    allow_patterns = [f"Edit({glob})" for glob in allow.get("edit", [])]
    allow_patterns += [f"Bash({cmd})" for cmd in allow.get("bash", [])]

    deny_patterns = [f"Bash({cmd})" for cmd in deny.get("bash", [])]
    deny_patterns += [f"WebFetch({pattern})" for pattern in deny.get("web_fetch", [])]

    return {
        "permissions": {
            "defaultMode": "acceptEdits",
            "allow": allow_patterns,
            "deny": deny_patterns,
        }
    }


def default_permissions_yaml() -> str:
    return yaml.safe_dump(DEFAULT_PERMISSIONS, sort_keys=False)
