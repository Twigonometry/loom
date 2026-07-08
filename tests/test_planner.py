from pathlib import Path

import pytest

from loom.agents.planner import Planner
from loom.executors.mock import MockExecutor
from loom.prompts.engine import PromptEngine
from loom.tickets.model import Status
from loom.tickets.store import TicketStore


@pytest.mark.asyncio
async def test_plan_from_spec_creates_tickets_with_resolved_dependencies(tmp_path: Path):
    plan_tickets = [
        {"title": "Base ticket", "description": "d1", "acceptance_criteria": "a1", "depends_on": []},
        {"title": "Dependent ticket", "description": "d2", "acceptance_criteria": "a2", "depends_on": [0]},
    ]
    executor = MockExecutor(plan_tickets=plan_tickets)
    store = TicketStore(tmp_path / "tickets")
    planner = Planner(executor, PromptEngine(), store, repo_root=tmp_path)

    tickets = await planner.plan_from_spec("Some spec text")

    assert len(tickets) == 2
    base, dependent = tickets
    assert base.status == Status.READY
    assert base.depends_on == []
    assert dependent.depends_on == [base.id]
    assert dependent.id == base.id + 1

    reloaded = store.list()
    assert len(reloaded) == 2


@pytest.mark.asyncio
async def test_plan_from_spec_allocates_ids_after_existing_tickets(tmp_path: Path):
    store = TicketStore(tmp_path / "tickets")
    from loom.tickets.model import Ticket
    store.save(Ticket(id=5, title="Existing", status=Status.DONE))

    executor = MockExecutor()
    planner = Planner(executor, PromptEngine(), store, repo_root=tmp_path)
    tickets = await planner.plan_from_spec("spec")

    assert [t.id for t in tickets] == [6, 7]
