from unittest.mock import AsyncMock, patch

import httpx
import pytest

from loom.config import ExecutorConfig
from loom.executors.ollama import DEFAULT_ENDPOINT as OLLAMA_DEFAULT_ENDPOINT
from loom.executors.ollama import OllamaExecutor
from loom.executors.registry import build_executor
from loom.executors.vllm import DEFAULT_ENDPOINT as VLLM_DEFAULT_ENDPOINT
from loom.executors.vllm import VLLMExecutor


def _response(status: int, json: dict, url: str) -> httpx.Response:
    return httpx.Response(status, json=json, request=httpx.Request("GET", url))


@pytest.mark.asyncio
async def test_ollama_list_models_uses_native_tags_route():
    executor = OllamaExecutor(endpoint="http://localhost:11434/v1", model="qwen3-coder")
    fake = _response(200, {"models": [{"name": "qwen3-coder"}, {"name": "llama3"}]},
                      "http://localhost:11434/api/tags")

    with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=fake)) as get:
        models = await executor.list_models()

    assert models == ["qwen3-coder", "llama3"]
    assert get.call_args.args[0] == "http://localhost:11434/api/tags"


@pytest.mark.asyncio
async def test_ollama_health_uses_native_version_route():
    executor = OllamaExecutor(endpoint="http://localhost:11434/v1", model="qwen3-coder")
    fake = _response(200, {"version": "0.1.0"}, "http://localhost:11434/api/version")

    with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=fake)) as get:
        assert await executor.health() is True

    assert get.call_args.args[0] == "http://localhost:11434/api/version"


@pytest.mark.asyncio
async def test_ollama_health_false_on_error():
    executor = OllamaExecutor(endpoint="http://localhost:11434/v1", model="qwen3-coder")
    fake = _response(500, {}, "http://localhost:11434/api/version")

    with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=fake)):
        assert await executor.health() is False


@pytest.mark.asyncio
async def test_vllm_health_uses_dedicated_health_route():
    executor = VLLMExecutor(endpoint="http://localhost:8000/v1", model="qwen3-coder")
    fake = _response(200, {}, "http://localhost:8000/health")

    with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=fake)) as get:
        assert await executor.health() is True

    assert get.call_args.args[0] == "http://localhost:8000/health"


@pytest.mark.asyncio
async def test_vllm_list_models_inherits_openai_spec_route():
    executor = VLLMExecutor(endpoint="http://localhost:8000/v1", model="qwen3-coder")
    fake = _response(200, {"data": [{"id": "qwen3-coder"}]}, "http://localhost:8000/v1/models")

    with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=fake)) as get:
        models = await executor.list_models()

    assert models == ["qwen3-coder"]
    assert get.call_args.args[0] == "http://localhost:8000/v1/models"


def test_registry_builds_ollama_executor_with_default_endpoint():
    executor = build_executor(ExecutorConfig(provider="ollama", model="qwen3-coder"))
    assert isinstance(executor, OllamaExecutor)
    assert executor.endpoint == OLLAMA_DEFAULT_ENDPOINT.rstrip("/")


def test_registry_builds_vllm_executor_with_default_endpoint():
    executor = build_executor(ExecutorConfig(provider="vllm", model="qwen3-coder"))
    assert isinstance(executor, VLLMExecutor)
    assert executor.endpoint == VLLM_DEFAULT_ENDPOINT.rstrip("/")


def test_registry_ollama_requires_model():
    with pytest.raises(ValueError):
        build_executor(ExecutorConfig(provider="ollama"))


def test_registry_vllm_requires_model():
    with pytest.raises(ValueError):
        build_executor(ExecutorConfig(provider="vllm"))


def test_registry_ollama_respects_custom_endpoint():
    executor = build_executor(
        ExecutorConfig(provider="ollama", model="qwen3-coder", endpoint="http://gpu-box:11434/v1")
    )
    assert executor.endpoint == "http://gpu-box:11434/v1"
