"""Executor backed by the `claude` CLI, run non-interactively (print mode)."""

from __future__ import annotations

import asyncio

from loom.executors.base import ExecutorContext, ImplementResult, PlanResult, ReviewResult
from loom.executors.parsing import extract_yaml_block


class ClaudeCodeExecutor:
    def __init__(self, model: str | None = None, binary: str = "claude"):
        self.model = model
        self.binary = binary

    async def _run(self, prompt: str, cwd) -> tuple[str, int]:
        args = [self.binary, "-p", prompt]
        if self.model:
            args += ["--model", self.model]
        proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=cwd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _stderr = await proc.communicate()
        return stdout.decode("utf-8", errors="replace"), proc.returncode

    async def plan(self, ctx: ExecutorContext) -> PlanResult:
        output, _ = await self._run(ctx.prompt, ctx.worktree)
        parsed = extract_yaml_block(output)
        tickets = parsed.get("tickets", []) if isinstance(parsed, dict) else parsed
        return PlanResult(tickets=tickets, raw_output=output)

    async def implement(self, ctx: ExecutorContext) -> ImplementResult:
        output, returncode = await self._run(ctx.prompt, ctx.worktree)
        return ImplementResult(raw_output=output, success=returncode == 0)

    async def review(self, ctx: ExecutorContext) -> ReviewResult:
        output, _ = await self._run(ctx.prompt, ctx.worktree)
        parsed = extract_yaml_block(output)
        return ReviewResult(
            passed=bool(parsed.get("passed", False)),
            comments=str(parsed.get("comments", "")),
            raw_output=output,
        )

    async def fix(self, ctx: ExecutorContext) -> ImplementResult:
        return await self.implement(ctx)
