"""TicketStore: CRUD over .loom/tickets/*.md files. Git is the persistence layer."""

from __future__ import annotations

from pathlib import Path

from loom.tickets.model import Status, Ticket


class TicketStore:
    def __init__(self, tickets_dir: Path):
        self.tickets_dir = tickets_dir
        self.tickets_dir.mkdir(parents=True, exist_ok=True)

    def path_for(self, ticket_id: int) -> Path:
        return self.tickets_dir / f"{ticket_id}.md"

    def list(self) -> list[Ticket]:
        tickets = []
        for path in sorted(self.tickets_dir.glob("*.md")):
            tickets.append(Ticket.from_markdown(path.read_text(encoding="utf-8")))
        return sorted(tickets, key=lambda t: t.id)

    def get(self, ticket_id: int) -> Ticket:
        path = self.path_for(ticket_id)
        if not path.exists():
            raise FileNotFoundError(f"No ticket with id {ticket_id}")
        return Ticket.from_markdown(path.read_text(encoding="utf-8"))

    def save(self, ticket: Ticket) -> None:
        self.path_for(ticket.id).write_text(ticket.to_markdown(), encoding="utf-8")

    def next_id(self) -> int:
        existing = [t.id for t in self.list()]
        return max(existing, default=0) + 1

    def filter(self, status: Status | None = None) -> list[Ticket]:
        tickets = self.list()
        if status is not None:
            tickets = [t for t in tickets if t.status == status]
        return tickets

    def ready_for_scheduling(self) -> list[Ticket]:
        all_tickets = {t.id: t for t in self.list()}
        ready = []
        for ticket in all_tickets.values():
            if ticket.status != Status.READY:
                continue
            deps_done = all(
                all_tickets.get(dep_id) is not None
                and all_tickets[dep_id].status == Status.DONE
                for dep_id in ticket.depends_on
            )
            if deps_done:
                ready.append(ticket)
        return ready
