"""Configuration module: loads and validates .loom/config.yaml, merged with
.loom/config_secret.yaml (gitignored by default — see `loom configure`,
which is what actually splits secret fields into it)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

DEFAULT_CONFIG_RELPATH = Path(".loom") / "config.yaml"
SECRET_CONFIG_RELPATH = Path(".loom") / "config_secret.yaml"


def deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge `override` into `base`, returning a new dict.
    Non-dict values in `override` win outright; nested dicts merge key by
    key rather than replacing the whole sub-dict."""
    merged: dict[str, Any] = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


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


class LoggingConfig(BaseModel):
    # Opt-out, not opt-in: every executor call (prompt/output/timing) is
    # traced to .loom/logs/executor_calls.jsonl by default — a parsing
    # failure is otherwise undiagnosable after the fact. Set false, or pass
    # --no-log to `loom plan`/`loom work`, for a run whose prompts/outputs
    # you don't want persisted to disk.
    log_executor_calls: bool = True


class LoomConfig(BaseModel):
    executor: ExecutorConfig = Field(default_factory=ExecutorConfig)
    autonomous: AutonomousConfig = Field(default_factory=AutonomousConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)

    @classmethod
    def load(cls, path: Path) -> "LoomConfig":
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return cls.model_validate(data)

    @classmethod
    def load_from_repo(cls, repo_root: Path) -> "LoomConfig":
        config_path = repo_root / DEFAULT_CONFIG_RELPATH
        secret_path = repo_root / SECRET_CONFIG_RELPATH

        data: dict = {}
        if config_path.exists():
            data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        if secret_path.exists():
            secret_data = yaml.safe_load(secret_path.read_text(encoding="utf-8")) or {}
            data = deep_merge(data, secret_data)

        if not data:
            return cls()
        return cls.model_validate(data)

    def to_yaml(self) -> str:
        return yaml.safe_dump(self.model_dump(), sort_keys=False)

    def save(self, path: Path) -> None:
        path.write_text(self.to_yaml(), encoding="utf-8")
