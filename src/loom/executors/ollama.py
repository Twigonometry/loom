"""Ollama executor: OpenAI-compatible chat/completions, but model listing
and health checks use Ollama's own native routes instead of the OpenAI spec
ones (Ollama doesn't serve /v1/models or /health)."""

from __future__ import annotations

import httpx

from loom.executors.openai_compatible import OpenAIExecutor

DEFAULT_ENDPOINT = "http://localhost:11434/v1"


class OllamaExecutor(OpenAIExecutor):
    def _root(self) -> str:
        return self.endpoint[: -len("/v1")] if self.endpoint.endswith("/v1") else self.endpoint

    async def list_models(self) -> list[str]:
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{self._root()}/api/tags", timeout=30)
            response.raise_for_status()
            data = response.json()
        return [item["name"] for item in data.get("models", [])]

    async def health(self) -> bool:
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{self._root()}/api/version", timeout=10)
                response.raise_for_status()
            return True
        except httpx.HTTPError:
            return False
