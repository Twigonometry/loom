"""PromptEngine: renders prompt templates for each Executor verb.

Placeholders use {{TOKEN}} and are substituted with plain str.replace, never
str.format — ticket bodies, diffs, and standards text can contain literal
`{`/`}` (code, JSON, etc.) that must not be treated as format fields.
"""

from __future__ import annotations

from pathlib import Path

from loom.tickets.model import Ticket

_TEMPLATES_DIR = Path(__file__).parent / "templates"

NO_STANDARDS_TEXT = "(no coding standards defined)"


def _render(template: str, mapping: dict[str, str]) -> str:
    rendered = template
    for key, value in mapping.items():
        rendered = rendered.replace("{{" + key + "}}", value)
    return rendered


class PromptEngine:
    def __init__(self, standards_path: Path | None = None):
        self.standards_path = standards_path

    def _standards_text(self) -> str:
        if self.standards_path and self.standards_path.exists():
            text = self.standards_path.read_text(encoding="utf-8").strip()
            return text or NO_STANDARDS_TEXT
        return NO_STANDARDS_TEXT

    def _load(self, name: str) -> str:
        return (_TEMPLATES_DIR / name).read_text(encoding="utf-8")

    def build_plan_prompt(self, spec_text: str) -> str:
        return _render(
            self._load("planner.md"),
            {"STANDARDS": self._standards_text(), "SPEC": spec_text},
        )

    def build_implement_prompt(self, ticket: Ticket) -> str:
        return _render(
            self._load("worker_implement.md"),
            {
                "TICKET_ID": str(ticket.id),
                "TICKET_TITLE": ticket.title,
                "STANDARDS": self._standards_text(),
                "DESCRIPTION": ticket.sections.get("Description", ""),
                "ACCEPTANCE_CRITERIA": ticket.sections.get("Acceptance Criteria", ""),
                "CONSTRAINTS": ticket.sections.get("Constraints", ""),
            },
        )

    def build_fix_prompt(self, ticket: Ticket, review_comments: str, diff: str) -> str:
        return _render(
            self._load("worker_fix.md"),
            {
                "TICKET_ID": str(ticket.id),
                "TICKET_TITLE": ticket.title,
                "REVIEW_COMMENTS": review_comments,
                "ACCEPTANCE_CRITERIA": ticket.sections.get("Acceptance Criteria", ""),
                "DIFF": diff,
            },
        )

    def build_review_prompt(self, ticket: Ticket, diff: str) -> str:
        return _render(
            self._load("reviewer.md"),
            {
                "TICKET_ID": str(ticket.id),
                "TICKET_TITLE": ticket.title,
                "STANDARDS": self._standards_text(),
                "ACCEPTANCE_CRITERIA": ticket.sections.get("Acceptance Criteria", ""),
                "DIFF": diff,
            },
        )
