"""Textual terminal dashboard. Consumes only DashboardAPI (plus one narrow
write path, submit_answer(), for replying to interactive prompts) — no
orchestration logic lives in this module."""

from __future__ import annotations

from pathlib import Path

from textual.app import App, ComposeResult
from textual.widgets import DataTable, Footer, Header, Input, Static

from loom.dashboard.api import DashboardAPI
from loom.tickets.model import Status

REFRESH_INTERVAL_SECONDS = 2.0
AWAITING_INPUT_MARKER = "⏳ "  # hourglass, flags rows needing a response


class LoomDashboard(App):
    CSS = """
    #summary { height: auto; padding: 1 2; }
    #prompt_panel { height: auto; padding: 0 2; color: $warning; }
    #answer_input { margin: 0 2; display: none; }
    #answer_input.visible { display: block; }
    """
    BINDINGS = [("q", "quit", "Quit"), ("r", "refresh_now", "Refresh")]

    def __init__(self, repo_root: Path):
        super().__init__()
        self.api = DashboardAPI(repo_root)
        self._selected_ticket_id: int | None = None

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(id="summary")
        yield DataTable(id="tickets")
        yield Static(id="prompt_panel")
        yield Input(id="answer_input", placeholder="Type a response and press Enter...")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#tickets", DataTable)
        table.cursor_type = "row"
        table.add_columns("ID", "Title", "Status", "Priority", "Depends On")
        self.refresh_data()
        self.set_interval(REFRESH_INTERVAL_SECONDS, self.refresh_data)

    def action_refresh_now(self) -> None:
        self.refresh_data()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if event.row_key.value is not None:
            self._selected_ticket_id = int(event.row_key.value)
        self._refresh_prompt_panel()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if self._selected_ticket_id is not None and event.value.strip():
            self.api.submit_answer(self._selected_ticket_id, event.value.strip())
            event.input.value = ""
        self.refresh_data()

    def refresh_data(self) -> None:
        table = self.query_one("#tickets", DataTable)
        table.clear()
        for ticket in self.api.tickets():
            status_text = ticket.status.value
            if ticket.status == Status.AWAITING_INPUT:
                status_text = AWAITING_INPUT_MARKER + status_text
            table.add_row(
                str(ticket.id),
                ticket.title,
                status_text,
                ticket.priority or "",
                ", ".join(str(d) for d in ticket.depends_on),
                key=str(ticket.id),
            )

        state = self.api.state_snapshot()
        worktree_count = len(state.get("active_worktrees", {}))
        suggestion_count = len(self.api.pending_suggestions())
        awaiting_count = sum(1 for t in self.api.tickets() if t.status == Status.AWAITING_INPUT)
        summary = self.query_one("#summary", Static)
        summary.update(
            f"Tickets: {len(self.api.tickets())}  |  "
            f"Active worktrees: {worktree_count}  |  "
            f"Awaiting input: {awaiting_count}  |  "
            f"Pending suggestions: {suggestion_count}"
        )

        self._refresh_prompt_panel()

    def _refresh_prompt_panel(self) -> None:
        panel = self.query_one("#prompt_panel", Static)
        answer_input = self.query_one("#answer_input", Input)

        prompt = self.api.pending_prompt(self._selected_ticket_id) if self._selected_ticket_id else None
        if prompt:
            panel.update(f"Ticket #{self._selected_ticket_id} is awaiting input:\n{prompt['text']}")
            answer_input.add_class("visible")
        else:
            panel.update("")
            answer_input.remove_class("visible")


def run_dashboard(repo_root: Path) -> None:
    LoomDashboard(repo_root).run()
