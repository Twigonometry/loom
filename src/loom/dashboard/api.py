"""DashboardAPI: the one surface both `loom status` and the Textual TUI are
allowed to use. Almost entirely read-only, with one narrow exception:
submit_answer() writes a mailbox file for a running InteractiveSession to
pick up — still no orchestration logic here or in either UI, just a file
write the polling session already watches for. A future web frontend can
reuse this same surface."""

from __future__ import annotations

import json
from pathlib import Path

from loom.scheduler import mailbox
from loom.scheduler.state import read_state
from loom.tickets.model import Status, Ticket
from loom.tickets.store import TicketStore


class DashboardAPI:
    def __init__(self, repo_root: Path):
        self.repo_root = repo_root
        self.loom_dir = repo_root / ".loom"
        self.ticket_store = TicketStore(self.loom_dir / "tickets")
        self.state_dir = self.loom_dir / "state"
        self.events_log = self.loom_dir / "logs" / "events.log"
        self.suggestions_dir = self.loom_dir / "suggestions"

    def tickets(self) -> list[Ticket]:
        return self.ticket_store.list()

    def tickets_by_status(self) -> dict[Status, list[Ticket]]:
        grouped: dict[Status, list[Ticket]] = {status: [] for status in Status}
        for ticket in self.tickets():
            grouped[ticket.status].append(ticket)
        return grouped

    def state_snapshot(self) -> dict:
        return read_state(self.state_dir)

    def recent_events(self, limit: int = 50) -> list[dict]:
        if not self.events_log.exists():
            return []
        lines = self.events_log.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines[-limit:]]

    def pending_suggestions(self) -> list[Path]:
        if not self.suggestions_dir.exists():
            return []
        return sorted(self.suggestions_dir.glob("*.md"))

    def pending_prompt(self, ticket_id: int) -> dict | None:
        return mailbox.read_prompt(self.state_dir, ticket_id)

    def submit_answer(self, ticket_id: int, response: str) -> None:
        mailbox.write_answer(self.state_dir, ticket_id, response)
