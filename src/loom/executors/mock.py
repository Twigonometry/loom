"""Deterministic executor used by the test suite. No LLM or subprocess involved."""

from __future__ import annotations

from loom.executors.base import ExecutorContext, ImplementResult, PlanResult, ReviewResult

DEFAULT_PLAN_TICKETS = [
    {
        "title": "First generated ticket",
        "description": "Do the first thing.",
        "acceptance_criteria": "It works.",
        "depends_on": [],
    },
    {
        "title": "Second generated ticket",
        "description": "Do the second thing.",
        "acceptance_criteria": "It also works.",
        "depends_on": [],
    },
]


class MockExecutor:
    """Deterministic Executor. `review_results` lets tests script a
    CHANGES_REQUESTED -> PASS sequence; it cycles the last entry once exhausted."""

    def __init__(
        self,
        plan_tickets: list[dict] | None = None,
        review_results: list[bool] | None = None,
        implement_filename: str = "IMPLEMENTED.txt",
    ):
        self.plan_tickets = plan_tickets if plan_tickets is not None else DEFAULT_PLAN_TICKETS
        self.review_results = review_results if review_results is not None else [True]
        self.implement_filename = implement_filename
        self._review_call_count = 0

    async def plan(self, ctx: ExecutorContext) -> PlanResult:
        return PlanResult(tickets=self.plan_tickets, raw_output="mock plan output")

    async def implement(self, ctx: ExecutorContext) -> ImplementResult:
        target = ctx.worktree / self.implement_filename
        target.write_text(f"implemented ticket {ctx.ticket_id}\n", encoding="utf-8")
        return ImplementResult(raw_output="mock implement output", success=True)

    async def review(self, ctx: ExecutorContext) -> ReviewResult:
        index = min(self._review_call_count, len(self.review_results) - 1)
        passed = self.review_results[index]
        self._review_call_count += 1
        comments = "" if passed else "Please address the mock-requested changes."
        return ReviewResult(passed=passed, comments=comments, raw_output="mock review output")

    async def fix(self, ctx: ExecutorContext) -> ImplementResult:
        target = ctx.worktree / self.implement_filename
        existing = target.read_text(encoding="utf-8") if target.exists() else ""
        target.write_text(existing + f"fixed ticket {ctx.ticket_id}\n", encoding="utf-8")
        return ImplementResult(raw_output="mock fix output", success=True)
