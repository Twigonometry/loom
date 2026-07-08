"""Executor interface: the only boundary between Loom and a concrete coding agent backend."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


@dataclass
class ExecutorContext:
    ticket_id: int
    prompt: str
    worktree: Path


@dataclass
class PlanResult:
    tickets: list[dict] = field(default_factory=list)
    raw_output: str = ""


@dataclass
class ImplementResult:
    raw_output: str = ""
    success: bool = True


@dataclass
class ReviewResult:
    passed: bool
    comments: str = ""
    raw_output: str = ""


class Executor(Protocol):
    async def plan(self, ctx: ExecutorContext) -> PlanResult: ...

    async def implement(self, ctx: ExecutorContext) -> ImplementResult: ...

    async def review(self, ctx: ExecutorContext) -> ReviewResult: ...

    async def fix(self, ctx: ExecutorContext) -> ImplementResult: ...
