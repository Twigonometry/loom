"""Textual terminal dashboard. Consumes only DashboardAPI — no orchestration
logic lives in this module."""

from __future__ import annotations

from pathlib import Path

from textual.app import App, ComposeResult
from textual.widgets import DataTable, Footer, Header, Static

from loom.dashboard.api import DashboardAPI

REFRESH_INTERVAL_SECONDS = 2.0


class LoomDashboard(App):
    CSS = """
    #summary { height: auto; padding: 1 2; }
    """
    BINDINGS = [("q", "quit", "Quit"), ("r", "refresh_now", "Refresh")]

    def __init__(self, repo_root: Path):
        super().__init__()
        self.api = DashboardAPI(repo_root)

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(id="summary")
        yield DataTable(id="tickets")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#tickets", DataTable)
        table.add_columns("ID", "Title", "Status", "Priority", "Depends On")
        self.refresh_data()
        self.set_interval(REFRESH_INTERVAL_SECONDS, self.refresh_data)

    def action_refresh_now(self) -> None:
        self.refresh_data()

    def refresh_data(self) -> None:
        table = self.query_one("#tickets", DataTable)
        table.clear()
        for ticket in self.api.tickets():
            table.add_row(
                str(ticket.id),
                ticket.title,
                ticket.status.value,
                ticket.priority or "",
                ", ".join(str(d) for d in ticket.depends_on),
            )

        state = self.api.state_snapshot()
        worktree_count = len(state.get("active_worktrees", {}))
        suggestion_count = len(self.api.pending_suggestions())
        summary = self.query_one("#summary", Static)
        summary.update(
            f"Tickets: {len(self.api.tickets())}  |  "
            f"Active worktrees: {worktree_count}  |  "
            f"Pending suggestions: {suggestion_count}"
        )


def run_dashboard(repo_root: Path) -> None:
    LoomDashboard(repo_root).run()
