from pathlib import Path

from loom.permissions import DEFAULT_PERMISSIONS, default_permissions_yaml, load_permissions, to_claude_settings


def test_load_permissions_falls_back_to_default_when_missing(tmp_path: Path):
    assert load_permissions(tmp_path / "permissions.yaml") == DEFAULT_PERMISSIONS


def test_load_permissions_reads_custom_file(tmp_path: Path):
    path = tmp_path / "permissions.yaml"
    path.write_text(
        "allow:\n  edit: ['**/*.py']\n  bash: []\ndeny:\n  bash: []\n  web_fetch: []\n",
        encoding="utf-8",
    )
    loaded = load_permissions(path)
    assert loaded["allow"]["edit"] == ["**/*.py"]


def test_default_permissions_yaml_round_trips_through_load(tmp_path: Path):
    path = tmp_path / "permissions.yaml"
    path.write_text(default_permissions_yaml(), encoding="utf-8")
    assert load_permissions(path) == DEFAULT_PERMISSIONS


def test_to_claude_settings_translates_allow_edit_and_bash():
    settings = to_claude_settings(
        {"allow": {"edit": ["**/*.py"], "bash": ["git status"]}, "deny": {}}
    )
    assert "Edit(**/*.py)" in settings["permissions"]["allow"]
    assert "Bash(git status)" in settings["permissions"]["allow"]


def test_to_claude_settings_translates_deny_bash_and_web_fetch():
    settings = to_claude_settings(
        {"allow": {}, "deny": {"bash": ["rm -rf *"], "web_fetch": ["domain:*"]}}
    )
    assert "Bash(rm -rf *)" in settings["permissions"]["deny"]
    assert "WebFetch(domain:*)" in settings["permissions"]["deny"]


def test_to_claude_settings_sets_accept_edits_default_mode():
    settings = to_claude_settings(DEFAULT_PERMISSIONS)
    assert settings["permissions"]["defaultMode"] == "acceptEdits"


def test_to_claude_settings_handles_empty_dict():
    settings = to_claude_settings({})
    assert settings == {
        "permissions": {"defaultMode": "acceptEdits", "allow": [], "deny": []}
    }
