"""Maps config.executor.provider -> a concrete Executor instance.

The Scheduler and Agents only ever depend on the `Executor` protocol; they
never import a concrete executor class directly.
"""

from __future__ import annotations

from loom.config import ExecutorConfig
from loom.executors.base import Executor
from loom.executors.claude_code import ClaudeCodeExecutor
from loom.executors.mock import MockExecutor
from loom.executors.ollama import DEFAULT_ENDPOINT as OLLAMA_DEFAULT_ENDPOINT
from loom.executors.ollama import OllamaExecutor
from loom.executors.openai_compatible import OpenAIExecutor
from loom.executors.vllm import DEFAULT_ENDPOINT as VLLM_DEFAULT_ENDPOINT
from loom.executors.vllm import VLLMExecutor


class UnknownExecutorProvider(Exception):
    pass


def build_executor(config: ExecutorConfig) -> Executor:
    if config.provider == "mock":
        return MockExecutor()
    if config.provider == "claude-code":
        return ClaudeCodeExecutor(
            model=config.model,
            anthropic_base_url=config.endpoint,
            anthropic_auth_token=config.auth_token,
            anthropic_api_key=config.api_key,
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
