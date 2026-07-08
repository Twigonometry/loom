"""Executor backed by any OpenAI-compatible chat-completions endpoint
(local llama.cpp/vLLM/Ollama/LM Studio servers, etc.).

Plan/Review share the same structured-YAML contract as ClaudeCodeExecutor.
Implement/Fix are a single chat-completion call with the response recorded
in the worktree — there is no local file-editing loop here, unlike a real
coding-agent CLI. That's a known MVP limitation versus `claude-code`.
"""

from __future__ import annotations

import httpx

from loom.executors.base import ExecutorContext, ImplementResult, PlanResult, ReviewResult
from loom.executors.parsing import extract_yaml_block

RESPONSE_NOTES_FILENAME = ".loom-openai-response.md"


class OpenAIExecutor:
    def __init__(self, endpoint: str, model: str, api_key: str | None = None):
        self.endpoint = endpoint.rstrip("/")
        self.model = model
        self.api_key = api_key

    async def _complete(self, prompt: str) -> str:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.endpoint}/chat/completions",
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": prompt}],
                },
                headers=headers,
                timeout=120,
            )
            response.raise_for_status()
            data = response.json()
        return data["choices"][0]["message"]["content"]

    async def plan(self, ctx: ExecutorContext) -> PlanResult:
        output = await self._complete(ctx.prompt)
        parsed = extract_yaml_block(output)
        tickets = parsed.get("tickets", []) if isinstance(parsed, dict) else parsed
        return PlanResult(tickets=tickets, raw_output=output)

    async def implement(self, ctx: ExecutorContext) -> ImplementResult:
        output = await self._complete(ctx.prompt)
        (ctx.worktree / RESPONSE_NOTES_FILENAME).write_text(output, encoding="utf-8")
        return ImplementResult(raw_output=output, success=True)

    async def review(self, ctx: ExecutorContext) -> ReviewResult:
        output = await self._complete(ctx.prompt)
        parsed = extract_yaml_block(output)
        return ReviewResult(
            passed=bool(parsed.get("passed", False)),
            comments=str(parsed.get("comments", "")),
            raw_output=output,
        )

    async def fix(self, ctx: ExecutorContext) -> ImplementResult:
        return await self.implement(ctx)
