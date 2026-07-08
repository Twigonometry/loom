"""Maps config.executor.provider -> a concrete Executor instance.

The Scheduler and Agents only ever depend on the `Executor` protocol; they
never import a concrete executor class directly.
"""

from __future__ import annotations

from loom.config import ExecutorConfig
from loom.executors.base import Executor
from loom.executors.claude_code import ClaudeCodeExecutor
from loom.executors.mock import MockExecutor
from loom.executors.openai_compatible import OpenAIExecutor


class UnknownExecutorProvider(Exception):
    pass


def build_executor(config: ExecutorConfig) -> Executor:
    if config.provider == "mock":
        return MockExecutor()
    if config.provider == "claude-code":
        return ClaudeCodeExecutor(model=config.model)
    if config.provider == "openai":
        if not config.endpoint or not config.model:
            raise ValueError("openai executor requires both 'endpoint' and 'model'")
        return OpenAIExecutor(
            endpoint=config.endpoint, model=config.model, api_key=config.api_key
        )
    raise UnknownExecutorProvider(f"Unknown executor provider: {config.provider!r}")
