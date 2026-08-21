"""Maps config.executor.provider -> a concrete Executor instance.

The Scheduler and Agents only ever depend on the `Executor` protocol; they
never import a concrete executor class directly.
"""

from __future__ import annotations

from pathlib import Path

from loom.config import AutonomousConfig, ExecutorConfig
from loom.executors.base import Executor
from loom.executors.claude_code import ClaudeCodeExecutor
from loom.executors.logging_executor import LoggingExecutor
from loom.executors.mock import MockExecutor
from loom.executors.ollama import DEFAULT_ENDPOINT as OLLAMA_DEFAULT_ENDPOINT
from loom.executors.ollama import OllamaExecutor
from loom.executors.openai_compatible import OpenAIExecutor
from loom.executors.vllm import DEFAULT_ENDPOINT as VLLM_DEFAULT_ENDPOINT
from loom.executors.vllm import VLLMExecutor
from loom.permissions import load_permissions


class UnknownExecutorProvider(Exception):
    pass


def _build_provider_executor(
    config: ExecutorConfig,
    autonomous: AutonomousConfig | None,
    permissions_path: Path | None,
    state_dir: Path | None,
    prompt_patterns_path: Path | None,
) -> Executor:
    if config.provider == "mock":
        return MockExecutor()
    if config.provider == "claude-code":
        is_autonomous = bool(autonomous and autonomous.enabled)
        # Only autonomous mode auto-resolves prompts against the allow-list;
        # conservative mode always asks a human, even for allow-listed things.
        permissions = load_permissions(permissions_path) if is_autonomous and permissions_path else None
        return ClaudeCodeExecutor(
            model=config.model,
            anthropic_base_url=config.endpoint,
            anthropic_auth_token=config.auth_token,
            anthropic_api_key=config.api_key,
            autonomous=is_autonomous,
            permissions=permissions,
            interactive=state_dir is not None,
            state_dir=state_dir,
            prompt_patterns_path=prompt_patterns_path,
        )
    if config.provider == "openai":
        if not config.endpoint or not config.model:
            raise ValueError("openai executor requires both 'endpoint' and 'model'")
        return OpenAIExecutor(
            endpoint=config.endpoint, model=config.model, api_key=config.api_key
        )
    if config.provider == "ollama":
        if not config.model:
            raise ValueError("ollama executor requires 'model'")
        return OllamaExecutor(
            endpoint=config.endpoint or OLLAMA_DEFAULT_ENDPOINT,
            model=config.model,
            api_key=config.api_key,
        )
    if config.provider == "vllm":
        if not config.model:
            raise ValueError("vllm executor requires 'model'")
        return VLLMExecutor(
            endpoint=config.endpoint or VLLM_DEFAULT_ENDPOINT,
            model=config.model,
            api_key=config.api_key,
        )
    raise UnknownExecutorProvider(f"Unknown executor provider: {config.provider!r}")


def build_executor(
    config: ExecutorConfig,
    autonomous: AutonomousConfig | None = None,
    permissions_path: Path | None = None,
    state_dir: Path | None = None,
    prompt_patterns_path: Path | None = None,
    log_path: Path | None = None,
) -> Executor:
    """Builds the provider-specific executor, then wraps it in
    LoggingExecutor when `log_path` is given — centralized here so every
    CLI command that calls build_executor() gets call tracing uniformly,
    regardless of provider, without Planner/Worker/Reviewer/Scheduler ever
    needing to know it's there."""
    executor = _build_provider_executor(
        config, autonomous, permissions_path, state_dir, prompt_patterns_path
    )
    if log_path is not None:
        return LoggingExecutor(executor, log_path)
    return executor
