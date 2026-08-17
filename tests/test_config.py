from pathlib import Path

import yaml

from loom.config import AutonomousConfig, LoomConfig, deep_merge


def test_defaults_match_spec():
    config = LoomConfig()
    assert config.executor.provider == "mock"
    assert config.autonomous.enabled is False
    assert config.autonomous.max_generated_tickets == 20
    assert config.autonomous.max_active_worktrees == 4
    assert config.autonomous.max_parallel_agents == 4
    assert config.autonomous.max_review_iterations == 3
    assert config.autonomous.max_dependency_depth == 4


def test_save_and_load_roundtrip(tmp_path: Path):
    config = LoomConfig(
        executor={"provider": "claude-code", "model": "opus"},
        autonomous=AutonomousConfig(enabled=True, max_parallel_agents=2),
    )
    path = tmp_path / "config.yaml"
    config.save(path)

    loaded = LoomConfig.load(path)
    assert loaded.executor.provider == "claude-code"
    assert loaded.executor.model == "opus"
    assert loaded.autonomous.enabled is True
    assert loaded.autonomous.max_parallel_agents == 2


def test_load_from_repo_without_config_returns_defaults(tmp_path: Path):
    config = LoomConfig.load_from_repo(tmp_path)
    assert config == LoomConfig()


def test_deep_merge_combines_nested_dicts():
    base = {"executor": {"provider": "openai", "model": "gpt-4"}}
    override = {"executor": {"api_key": "secret"}}
    merged = deep_merge(base, override)
    assert merged == {"executor": {"provider": "openai", "model": "gpt-4", "api_key": "secret"}}


def test_deep_merge_override_wins_on_conflicting_scalar():
    assert deep_merge({"a": 1}, {"a": 2}) == {"a": 2}


def test_deep_merge_does_not_mutate_inputs():
    base = {"executor": {"provider": "openai"}}
    override = {"executor": {"api_key": "secret"}}
    deep_merge(base, override)
    assert base == {"executor": {"provider": "openai"}}
    assert override == {"executor": {"api_key": "secret"}}


def test_load_from_repo_merges_config_and_secret_files(tmp_path: Path):
    loom_dir = tmp_path / ".loom"
    loom_dir.mkdir()
    (loom_dir / "config.yaml").write_text(
        yaml.safe_dump({"executor": {"provider": "openai", "model": "gpt-4", "endpoint": "http://x"}}),
        encoding="utf-8",
    )
    (loom_dir / "config_secret.yaml").write_text(
        yaml.safe_dump({"executor": {"api_key": "sk-abc"}}), encoding="utf-8"
    )

    config = LoomConfig.load_from_repo(tmp_path)
    assert config.executor.provider == "openai"
    assert config.executor.model == "gpt-4"
    assert config.executor.api_key == "sk-abc"


def test_load_from_repo_works_with_only_secret_file(tmp_path: Path):
    loom_dir = tmp_path / ".loom"
    loom_dir.mkdir()
    (loom_dir / "config_secret.yaml").write_text(
        yaml.safe_dump({"executor": {"api_key": "sk-abc"}}), encoding="utf-8"
    )

    config = LoomConfig.load_from_repo(tmp_path)
    assert config.executor.api_key == "sk-abc"
    assert config.executor.provider == "mock"  # falls back to the field default
