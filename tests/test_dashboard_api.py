from pathlib import Path

from loom.dashboard.api import DashboardAPI
from loom.scheduler.events import EventBus
from loom.scheduler.state import write_state
from loom.tickets.model import Status, Ticket
from loom.tickets.store import TicketStore


def test_tickets_by_status_groups_correctly(tmp_path: Path):
    store = TicketStore(tmp_path / ".loom" / "tickets")
    store.save(Ticket(id=1, title="A", status=Status.READY))
    store.save(Ticket(id=2, title="B", status=Status.DONE))
    store.save(Ticket(id=3, title="C", status=Status.DONE))

    api = DashboardAPI(tmp_path)
    grouped = api.tickets_by_status()

    assert [t.id for t in grouped[Status.READY]] == [1]
    assert [t.id for t in grouped[Status.DONE]] == [2, 3]
    assert grouped[Status.BLOCKED] == []


def test_state_snapshot_reads_written_state(tmp_path: Path):
    api = DashboardAPI(tmp_path)
    write_state(tmp_path / ".loom" / "state", {"queue": {"1": "Done"}})

    snapshot = api.state_snapshot()
    assert snapshot["queue"] == {"1": "Done"}


def test_state_snapshot_empty_when_no_state_yet(tmp_path: Path):
    api = DashboardAPI(tmp_path)
    assert api.state_snapshot() == {}


def test_recent_events_reads_event_log(tmp_path: Path):
    log_path = tmp_path / ".loom" / "logs" / "events.log"
    bus = EventBus(log_path=log_path)
    bus.emit("ticket.done", ticket_id=1)
    bus.emit("ticket.blocked", ticket_id=2)

    api = DashboardAPI(tmp_path)
    events = api.recent_events()
    assert [e["type"] for e in events] == ["ticket.done", "ticket.blocked"]


def test_pending_suggestions_lists_markdown_files(tmp_path: Path):
    suggestions_dir = tmp_path / ".loom" / "suggestions"
    suggestions_dir.mkdir(parents=True)
    (suggestions_dir / "1.md").write_text("suggestion", encoding="utf-8")

    api = DashboardAPI(tmp_path)
    assert [p.name for p in api.pending_suggestions()] == ["1.md"]


def test_pending_prompt_none_when_no_prompt_written(tmp_path: Path):
    api = DashboardAPI(tmp_path)
    assert api.pending_prompt(1) is None


def test_pending_prompt_reads_mailbox(tmp_path: Path):
    api = DashboardAPI(tmp_path)
    from loom.scheduler import mailbox
    mailbox.write_prompt(api.state_dir, 1, "Allow edit?")

    prompt = api.pending_prompt(1)
    assert prompt["text"] == "Allow edit?"


def test_submit_answer_writes_mailbox(tmp_path: Path):
    api = DashboardAPI(tmp_path)
    from loom.scheduler import mailbox

    api.submit_answer(1, "yes")
    assert mailbox.read_answer(api.state_dir, 1) == "yes"
