from pathlib import Path

import pytest

from loom.agents.reviewer import Reviewer
from loom.agents.worker import Worker
from loom.config import AutonomousConfig, LoomConfig
from loom.executors.mock import MockExecutor
from loom.git.workspace import GitWorkspace
from loom.prompts.engine import PromptEngine
from loom.scheduler.events import EventBus
from loom.scheduler.scheduler import Scheduler
from loom.scheduler.state import read_state
from loom.tickets.model import Status, Ticket
from loom.tickets.store import TicketStore


def build_scheduler(tmp_git_repo: Path, executor, config: LoomConfig | None = None):
    store = TicketStore(tmp_git_repo / ".loom" / "tickets")
    ws = GitWorkspace(tmp_git_repo)
    prompt_engine = PromptEngine()
    worker = Worker(executor, prompt_engine, ws)
    reviewer = Reviewer(executor, prompt_engine, ws)
    config = config or LoomConfig()
    event_bus = EventBus(log_path=tmp_git_repo / ".loom" / "logs" / "events.log")
    state_dir = tmp_git_repo / ".loom" / "state"
    scheduler = Scheduler(store, worker, reviewer, config, state_dir, event_bus)
    return scheduler, store, state_dir, event_bus


@pytest.mark.asyncio
async def test_scheduler_takes_ready_ticket_to_done(tmp_git_repo: Path):
    executor = MockExecutor(review_results=[True])
    scheduler, store, state_dir, _ = build_scheduler(tmp_git_repo, executor)
    store.save(Ticket(id=1, title="Do the thing", status=Status.READY,
                       sections={"Acceptance Criteria": "It works."}))

    await scheduler.run_once()

    ticket = store.get(1)
    assert ticket.status == Status.DONE

    state = read_state(state_dir)
    assert state["queue"]["1"] == "Done"


@pytest.mark.asyncio
async def test_scheduler_handles_changes_requested_then_pass(tmp_git_repo: Path):
    executor = MockExecutor(review_results=[False, True])
    scheduler, store, _, event_bus = build_scheduler(tmp_git_repo, executor)
    store.save(Ticket(id=1, title="Do the thing", status=Status.READY,
                       sections={"Acceptance Criteria": "It works."}))

    await scheduler.run_once()

    ticket = store.get(1)
    assert ticket.status == Status.DONE
    assert ticket.review_iterations == 1
    event_types = [e.type for e in event_bus.events]
    assert "ticket.changes_requested" in event_types
    assert "ticket.done" in event_types


@pytest.mark.asyncio
async def test_scheduler_blocks_after_max_review_iterations(tmp_git_repo: Path):
    executor = MockExecutor(review_results=[False])  # always fails
    config = LoomConfig(autonomous=AutonomousConfig(max_review_iterations=2))
    scheduler, store, _, event_bus = build_scheduler(tmp_git_repo, executor, config=config)
    store.save(Ticket(id=1, title="Do the thing", status=Status.READY,
                       sections={"Acceptance Criteria": "It works."}))

    await scheduler.run_once()

    ticket = store.get(1)
    assert ticket.status == Status.BLOCKED
    assert ticket.review_iterations == 2
    event_types = [e.type for e in event_bus.events]
    assert "ticket.blocked" in event_types


@pytest.mark.asyncio
async def test_scheduler_respects_dependency_order(tmp_git_repo: Path):
    executor = MockExecutor(review_results=[True])
    scheduler, store, _, _ = build_scheduler(tmp_git_repo, executor)
    store.save(Ticket(id=1, title="Base", status=Status.READY,
                       sections={"Acceptance Criteria": "ok"}))
    store.save(Ticket(id=2, title="Dependent", status=Status.READY, depends_on=[1],
                       sections={"Acceptance Criteria": "ok"}))

    await scheduler.run_once()

    assert store.get(1).status == Status.DONE
    assert store.get(2).status == Status.DONE


@pytest.mark.asyncio
async def test_scheduler_leaves_unmet_dependency_untouched(tmp_git_repo: Path):
    executor = MockExecutor(review_results=[True])
    scheduler, store, _, _ = build_scheduler(tmp_git_repo, executor)
    store.save(Ticket(id=2, title="Dependent", status=Status.READY, depends_on=[99],
                       sections={"Acceptance Criteria": "ok"}))

    await scheduler.run_once()

    assert store.get(2).status == Status.READY
