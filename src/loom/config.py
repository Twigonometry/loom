"""Configuration module: loads and validates .loom/config.yaml."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field

DEFAULT_CONFIG_RELPATH = Path(".loom") / "config.yaml"


class ExecutorConfig(BaseModel):
    provider: str = "mock"
    model: str | None = None
    endpoint: str | None = None
    api_key: str | None = None
    # Distinct from api_key: Claude Code's own ANTHROPIC_AUTH_TOKEN, used for
    # custom/proxy auth (e.g. a local model server) rather than a real
    # Anthropic API key.
    auth_token: str | None = None


class AutonomousConfig(BaseModel):
    enabled: bool = False
    max_generated_tickets: int = 20
    max_active_worktrees: int = 4
    max_parallel_agents: int = 4
    max_review_iterations: int = 3
    max_dependency_depth: int = 4


class LoomConfig(BaseModel):
    executor: ExecutorConfig = Field(default_factory=ExecutorConfig)
    autonomous: AutonomousConfig = Field(default_factory=AutonomousConfig)

    @classmethod
    def load(cls, path: Path) -> "LoomConfig":
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return cls.model_validate(data)

    @classmethod
    def load_from_repo(cls, repo_root: Path) -> "LoomConfig":
        config_path = repo_root / DEFAULT_CONFIG_RELPATH
        if not config_path.exists():
            return cls()
        return cls.load(config_path)

    def to_yaml(self) -> str:
        return yaml.safe_dump(self.model_dump(), sort_keys=False)

    def save(self, path: Path) -> None:
        path.write_text(self.to_yaml(), encoding="utf-8")
