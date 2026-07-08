from pathlib import Path

from loom.tickets.model import Status, Ticket
from loom.tickets.store import TicketStore


def make_ticket(id: int, status: Status = Status.BACKLOG, depends_on=None) -> Ticket:
    return Ticket(
        id=id,
        title=f"Ticket {id}",
        status=status,
        depends_on=depends_on or [],
        sections={"Description": "Do something.", "Acceptance Criteria": "It works."},
    )


def test_save_and_load_roundtrip(tmp_path: Path):
    store = TicketStore(tmp_path / "tickets")
    ticket = make_ticket(1, status=Status.READY)
    store.save(ticket)

    loaded = store.get(1)
    assert loaded.id == 1
    assert loaded.status == Status.READY
    assert loaded.sections["Description"] == "Do something."
    assert loaded.sections["Acceptance Criteria"] == "It works."


def test_next_id_increments(tmp_path: Path):
    store = TicketStore(tmp_path / "tickets")
    assert store.next_id() == 1
    store.save(make_ticket(1))
    assert store.next_id() == 2
    store.save(make_ticket(5))
    assert store.next_id() == 6


def test_filter_by_status(tmp_path: Path):
    store = TicketStore(tmp_path / "tickets")
    store.save(make_ticket(1, status=Status.READY))
    store.save(make_ticket(2, status=Status.DONE))
    ready = store.filter(status=Status.READY)
    assert [t.id for t in ready] == [1]


def test_ready_for_scheduling_respects_depends_on(tmp_path: Path):
    store = TicketStore(tmp_path / "tickets")
    store.save(make_ticket(1, status=Status.DONE))
    store.save(make_ticket(2, status=Status.READY, depends_on=[1]))
    store.save(make_ticket(3, status=Status.READY, depends_on=[99]))  # dep not done

    ready_ids = {t.id for t in store.ready_for_scheduling()}
    assert ready_ids == {2}


def test_missing_ticket_raises(tmp_path: Path):
    store = TicketStore(tmp_path / "tickets")
    try:
        store.get(42)
        assert False, "expected FileNotFoundError"
    except FileNotFoundError:
        pass
