"""Reviewer agent: evaluates a ticket's diff against its acceptance criteria."""

from __future__ import annotations

from loom.executors.base import Executor, ExecutorContext, ReviewResult
from loom.git.workspace import GitWorkspace, WorktreeInfo
from loom.prompts.engine import PromptEngine
from loom.tickets.model import Ticket


class Reviewer:
    def __init__(self, executor: Executor, prompt_engine: PromptEngine, git_workspace: GitWorkspace):
        self.executor = executor
        self.prompt_engine = prompt_engine
        self.git_workspace = git_workspace

    async def review(self, ticket: Ticket, worktree_info: WorktreeInfo) -> ReviewResult:
        diff = self.git_workspace.diff(worktree_info.path, worktree_info.base_branch)
        prompt = self.prompt_engine.build_review_prompt(ticket, diff)
        ctx = ExecutorContext(ticket_id=ticket.id, prompt=prompt, worktree=worktree_info.path)
        return await self.executor.review(ctx)
