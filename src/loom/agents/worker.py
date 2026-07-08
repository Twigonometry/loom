"""Worker agent: implements a ticket in its own worktree, then applies fixes
requested by the Reviewer."""

from __future__ import annotations

from loom.executors.base import Executor, ExecutorContext
from loom.git.workspace import GitWorkspace, WorktreeInfo
from loom.prompts.engine import PromptEngine
from loom.tickets.model import Ticket


class Worker:
    def __init__(self, executor: Executor, prompt_engine: PromptEngine, git_workspace: GitWorkspace):
        self.executor = executor
        self.prompt_engine = prompt_engine
        self.git_workspace = git_workspace

    async def implement(self, ticket: Ticket) -> WorktreeInfo:
        worktree_info = self.git_workspace.create_worktree(ticket.id, ticket.slug)
        prompt = self.prompt_engine.build_implement_prompt(ticket)
        ctx = ExecutorContext(ticket_id=ticket.id, prompt=prompt, worktree=worktree_info.path)
        await self.executor.implement(ctx)
        self.git_workspace.commit_all(
            worktree_info.path, f"Implement ticket #{ticket.id}: {ticket.title}"
        )
        return worktree_info

    async def fix(self, ticket: Ticket, worktree_info: WorktreeInfo, review_comments: str) -> None:
        diff = self.git_workspace.diff(worktree_info.path, worktree_info.base_branch)
        prompt = self.prompt_engine.build_fix_prompt(ticket, review_comments, diff)
        ctx = ExecutorContext(ticket_id=ticket.id, prompt=prompt, worktree=worktree_info.path)
        await self.executor.fix(ctx)
        self.git_workspace.commit_all(
            worktree_info.path, f"Address review feedback for ticket #{ticket.id}"
        )
