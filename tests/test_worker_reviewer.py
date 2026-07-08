from pathlib import Path

import pytest

from loom.agents.reviewer import Reviewer
from loom.agents.worker import Worker
from loom.executors.mock import MockExecutor
from loom.git.workspace import GitWorkspace
from loom.prompts.engine import PromptEngine
from loom.tickets.model import Status, Ticket


def make_ticket(id: int = 1) -> Ticket:
    return Ticket(
        id=id,
        title="Add feature",
        status=Status.READY,
        sections={"Description": "Do it.", "Acceptance Criteria": "Works."},
    )


@pytest.mark.asyncio
async def test_worker_implement_creates_worktree_and_commits(tmp_git_repo: Path):
    executor = MockExecutor()
    ws = GitWorkspace(tmp_git_repo)
    worker = Worker(executor, PromptEngine(), ws)

    info = await worker.implement(make_ticket(1))

    assert info.path.exists()
    assert (info.path / "IMPLEMENTED.txt").exists()
    assert ws.has_changes(info.path) is False  # committed


@pytest.mark.asyncio
async def test_reviewer_pass_on_first_try(tmp_git_repo: Path):
    executor = MockExecutor(review_results=[True])
    ws = GitWorkspace(tmp_git_repo)
    worker = Worker(executor, PromptEngine(), ws)
    reviewer = Reviewer(executor, PromptEngine(), ws)

    ticket = make_ticket(2)
    info = await worker.implement(ticket)
    result = await reviewer.review(ticket, info)

    assert result.passed is True


@pytest.mark.asyncio
async def test_reviewer_changes_requested_then_worker_fix_then_pass(tmp_git_repo: Path):
    executor = MockExecutor(review_results=[False, True])
    ws = GitWorkspace(tmp_git_repo)
    worker = Worker(executor, PromptEngine(), ws)
    reviewer = Reviewer(executor, PromptEngine(), ws)

    ticket = make_ticket(3)
    info = await worker.implement(ticket)

    first = await reviewer.review(ticket, info)
    assert first.passed is False
    assert first.comments

    await worker.fix(ticket, info, first.comments)
    second = await reviewer.review(ticket, info)
    assert second.passed is True
