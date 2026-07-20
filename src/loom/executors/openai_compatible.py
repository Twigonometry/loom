"""Generic executor backed by any OpenAI-compatible chat-completions
endpoint. Subclass and override list_models()/health() for backends whose
routes differ from the plain OpenAI spec (see ollama.py, vllm.py) — the
defaults here assume /v1/chat/completions and /v1/models.

Plan/Review share the same structured-YAML contract as ClaudeCodeExecutor.
Implement/Fix have no native file-editing tool calling, unlike a real
coding-agent CLI, so they use the SEARCH/REPLACE block protocol in
file_edit.py instead.
"""

from __future__ import annotations

import httpx

from loom.executors.base import ExecutorContext, ImplementResult, PlanResult, ReviewResult
from loom.executors.file_edit import EDIT_FORMAT_INSTRUCTIONS, apply_edit_blocks
from loom.executors.parsing import extract_yaml_block


class OpenAIExecutor:
    def __init__(self, endpoint: str, model: str, api_key: str | None = None):
        self.endpoint = endpoint.rstrip("/")
        self.model = model
        self.api_key = api_key

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    async def generate(self, prompt: str) -> str:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.endpoint}/chat/completions",
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": prompt}],
                },
                headers=self._headers(),
                timeout=120,
            )
            response.raise_for_status()
            data = response.json()
        return data["choices"][0]["message"]["content"]

    async def list_models(self) -> list[str]:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.endpoint}/models", headers=self._headers(), timeout=30
            )
            response.raise_for_status()
            data = response.json()
        return [item["id"] for item in data.get("data", [])]

    async def health(self) -> bool:
        try:
            await self.list_models()
            return True
        except httpx.HTTPError:
            return False

    async def plan(self, ctx: ExecutorContext) -> PlanResult:
        output = await self.generate(ctx.prompt)
        parsed = extract_yaml_block(output)
        tickets = parsed.get("tickets", []) if isinstance(parsed, dict) else parsed
        return PlanResult(tickets=tickets, raw_output=output)

    async def implement(self, ctx: ExecutorContext) -> ImplementResult:
        prompt = f"{ctx.prompt}\n\n{EDIT_FORMAT_INSTRUCTIONS}"
        output = await self.generate(prompt)
        apply_edit_blocks(ctx.worktree, output)
        return ImplementResult(raw_output=output, success=True)

    async def review(self, ctx: ExecutorContext) -> ReviewResult:
        output = await self.generate(ctx.prompt)
        parsed = extract_yaml_block(output)
        return ReviewResult(
            passed=bool(parsed.get("passed", False)),
            comments=str(parsed.get("comments", "")),
            raw_output=output,
        )

    async def fix(self, ctx: ExecutorContext) -> ImplementResult:
        return await self.implement(ctx)
