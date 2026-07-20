"""vLLM executor: already OpenAI-spec compliant for chat/completions and
/v1/models, but health checks use vLLM's dedicated /health route instead of
the generic list_models()-based probe."""

from __future__ import annotations

import httpx

from loom.executors.openai_compatible import OpenAIExecutor

DEFAULT_ENDPOINT = "http://localhost:8000/v1"


class VLLMExecutor(OpenAIExecutor):
    def _root(self) -> str:
        return self.endpoint[: -len("/v1")] if self.endpoint.endswith("/v1") else self.endpoint

    async def health(self) -> bool:
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{self._root()}/health", timeout=10)
                response.raise_for_status()
            return True
        except httpx.HTTPError:
            return False
