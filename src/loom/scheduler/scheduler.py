"""Scheduler: the async loop behind `loom work`.

Repeatedly picks up Ready tickets whose dependencies are Done, drives them
through implement -> review -> (fix -> review)* -> Done/Blocked, honoring
concurrency limits, and mirrors state to disk after every transition.
"""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

from loom.agents.reviewer import Reviewer
from loom.agents.worker import Worker
from loom.config import LoomConfig
from loom.git.workspace import WorktreeInfo
from loom.scheduler import mailbox
from loom.scheduler.events import EventBus
from loom.scheduler.state import write_state
from loom.tickets.model import Status, Ticket
from loom.tickets.store import TicketStore

INPUT_WATCH_POLL_SECONDS = 0.3


class Scheduler:
    def __init__(
        self,
        ticket_store: TicketStore,
        worker: Worker,
        reviewer: Reviewer,
        config: LoomConfig,
        state_dir: Path,
        event_bus: EventBus,
    ):
        self.ticket_store = ticket_store
        self.worker = worker
        self.reviewer = reviewer
        self.config = config
        self.state_dir = state_dir
        self.event_bus = event_bus
        self._agent_semaphore = asyncio.Semaphore(config.autonomous.max_parallel_agents)
        self._worktree_semaphore = asyncio.Semaphore(config.autonomous.max_active_worktrees)
        self._worktrees: dict[int, WorktreeInfo] = {}

    async def run_once(self) -> None:
        """Drain the currently-eligible ticket queue, including tickets that
        become eligible as their dependencies complete. Returns once no
        Ready ticket has its dependencies satisfied and nothing is in flight."""
        in_flight: set[int] = set()
        while True:
            ready = [
                t for t in self.ticket_store.ready_for_scheduling()
                if t.id not in in_flight
            ]
            if not ready:
                break
            in_flight.update(t.id for t in ready)
            await asyncio.gather(*(self._process_ticket(t) for t in ready))
            in_flight.clear()

    async def _process_ticket(self, ticket: Ticket) -> None:
        async with self._agent_semaphore, self._worktree_semaphore:
            ticket.status = Status.CODING
            self.ticket_store.save(ticket)
            self.event_bus.emit("ticket.coding", ticket_id=ticket.id)

            worktree_info = await self._with_input_watch(ticket, self.worker.implement(ticket))
            self._worktrees[ticket.id] = worktree_info
            self._write_state()

            max_iterations = self.config.autonomous.max_review_iterations
            while True:
                ticket.status = Status.REVIEW
                self.ticket_store.save(ticket)
                self.event_bus.emit("ticket.review", ticket_id=ticket.id)

                result = await self.reviewer.review(ticket, worktree_info)

                if result.passed:
                    ticket.status = Status.DONE
                    self.ticket_store.save(ticket)
                    self.event_bus.emit("ticket.done", ticket_id=ticket.id)
                    break

                ticket.review_iterations += 1
                if ticket.review_iterations >= max_iterations:
                    ticket.status = Status.BLOCKED
                    self.ticket_store.save(ticket)
                    self.event_bus.emit(
                        "ticket.blocked", ticket_id=ticket.id, comments=result.comments
                    )
                    break

                ticket.status = Status.CHANGES_REQUESTED
                self.ticket_store.save(ticket)
                self.event_bus.emit(
                    "ticket.changes_requested", ticket_id=ticket.id, comments=result.comments
                )
                await self._with_input_watch(
                    ticket, self.worker.fix(ticket, worktree_info, result.comments)
                )
                ticket.status = Status.CODING
                self.ticket_store.save(ticket)

            self._write_state()

    async def _with_input_watch(self, ticket: Ticket, coro):
        """Runs `coro` (a Worker.implement/fix call) while separately
        polling the interactive-session mailbox to reflect AWAITING_INPUT
        status — entirely decoupled from Executor/Worker, which never see
        TicketStore or EventBus, by watching the same on-disk mailbox
        InteractiveSession itself reads/writes."""
        watcher = asyncio.create_task(self._watch_for_awaiting_input(ticket))
        try:
            return await coro
        finally:
            watcher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watcher

    async def _watch_for_awaiting_input(self, ticket: Ticket) -> None:
        awaiting = False
        while True:
            prompt = mailbox.read_prompt(self.state_dir, ticket.id)
            if prompt and not awaiting:
                awaiting = True
                ticket.status = Status.AWAITING_INPUT
                self.ticket_store.save(ticket)
                self.event_bus.emit(
                    "ticket.awaiting_input", ticket_id=ticket.id, text=prompt.get("text")
                )
            elif not prompt and awaiting:
                awaiting = False
                ticket.status = Status.CODING
                self.ticket_store.save(ticket)
                self.event_bus.emit("ticket.input_received", ticket_id=ticket.id)
            await asyncio.sleep(INPUT_WATCH_POLL_SECONDS)

    def _write_state(self) -> None:
        tickets = self.ticket_store.list()
        queue = {t.id: t.status.value for t in tickets}
        active_worktrees = {
            ticket_id: {
                "path": str(info.path),
                "branch": info.branch,
                "base_branch": info.base_branch,
            }
            for ticket_id, info in self._worktrees.items()
        }
        write_state(
            self.state_dir,
            {"queue": queue, "active_worktrees": active_worktrees},
        )
