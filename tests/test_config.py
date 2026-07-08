from pathlib import Path

from loom.config import AutonomousConfig, LoomConfig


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
