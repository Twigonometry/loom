"""LoggingExecutor: wraps any Executor and traces every plan/implement/
review/fix call to .loom/logs/executor_calls.jsonl — prompt, raw output,
timing, and outcome — so a parsing failure (or anything else) is
diagnosable after the fact without needing to reproduce it.

Wrapping happens once, centrally, in registry.build_executor() — every CLI
command that builds an executor gets tracing automatically, and none of
Planner/Worker/Reviewer/Scheduler need to know it's there, since this
implements the exact same Executor protocol as whatever it wraps.

Entry schema is a plain span shape (name/start_time/duration/status/
inputs/outputs/attributes/error) close enough to OpenTelemetry/MLflow trace
conventions that a JSONL-to-mlflow import script wouldn't need much
translation, without pulling in mlflow itself as a dependency.

Never swallows exceptions — logs the failure, then re-raises.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from loom.executors.base import Executor, ExecutorContext, ImplementResult, PlanResult, ReviewResult


class LoggingExecutor:
    def __init__(self, inner: Executor, log_path: Path):
        self.inner = inner
        self.log_path = log_path
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    async def _traced(
        self, verb: str, ctx: ExecutorContext, method: Callable[[ExecutorContext], Awaitable[Any]]
    ) -> Any:
        started_at = datetime.now(timezone.utc).isoformat()
        start = time.monotonic()
        try:
            result = await method(ctx)
        except Exception as exc:
            self._write(verb, ctx, started_at, time.monotonic() - start, "ERROR", None, exc)
            raise
        self._write(verb, ctx, started_at, time.monotonic() - start, "OK", result, None)
        return result

    def _write(
        self,
        verb: str,
        ctx: ExecutorContext,
        started_at: str,
        duration_s: float,
        status: str,
        result: Any | None,
        exc: Exception | None,
    ) -> None:
        entry = {
            "name": f"{type(self.inner).__name__}.{verb}",
            "start_time": started_at,
            "duration_s": round(duration_s, 3),
            "status": status,
            "attributes": {
                "ticket_id": ctx.ticket_id,
                "verb": verb,
                "executor": type(self.inner).__name__,
            },
            "inputs": {"prompt": ctx.prompt},
            "outputs": {"raw_output": getattr(result, "raw_output", None)} if result is not None else None,
            "error": f"{type(exc).__name__}: {exc}" if exc is not None else None,
        }
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")

    async def plan(self, ctx: ExecutorContext) -> PlanResult:
        return await self._traced("plan", ctx, self.inner.plan)

    async def implement(self, ctx: ExecutorContext) -> ImplementResult:
        return await self._traced("implement", ctx, self.inner.implement)

    async def review(self, ctx: ExecutorContext) -> ReviewResult:
        return await self._traced("review", ctx, self.inner.review)

    async def fix(self, ctx: ExecutorContext) -> ImplementResult:
        return await self._traced("fix", ctx, self.inner.fix)
