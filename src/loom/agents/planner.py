"""Planner agent: turns a specification into a dependency-aware ticket set."""

from __future__ import annotations

from pathlib import Path

from loom.executors.base import Executor, ExecutorContext
from loom.prompts.engine import PromptEngine
from loom.tickets.model import Status, Ticket
from loom.tickets.store import TicketStore


class Planner:
    def __init__(
        self,
        executor: Executor,
        prompt_engine: PromptEngine,
        ticket_store: TicketStore,
        repo_root: Path,
    ):
        self.executor = executor
        self.prompt_engine = prompt_engine
        self.ticket_store = ticket_store
        self.repo_root = repo_root

    async def plan_from_spec(self, spec_text: str) -> list[Ticket]:
        prompt = self.prompt_engine.build_plan_prompt(spec_text)
        ctx = ExecutorContext(ticket_id=0, prompt=prompt, worktree=self.repo_root)
        result = await self.executor.plan(ctx)

        drafts = result.tickets
        first_id = self.ticket_store.next_id()
        index_to_id = {index: first_id + index for index in range(len(drafts))}

        tickets: list[Ticket] = []
        for index, draft in enumerate(drafts):
            local_deps = draft.get("depends_on") or []
            depends_on = [index_to_id[dep] for dep in local_deps if dep in index_to_id]
            ticket = Ticket(
                id=index_to_id[index],
                title=draft["title"],
                status=Status.READY,
                depends_on=depends_on,
                sections={
                    "Description": draft.get("description", ""),
                    "Acceptance Criteria": draft.get("acceptance_criteria", ""),
                },
            )
            self.ticket_store.save(ticket)
            tickets.append(ticket)

        return tickets
