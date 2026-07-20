"""Ticket data model: frontmatter + Markdown body sections."""

from __future__ import annotations

from enum import Enum

import yaml
from pydantic import BaseModel, Field

FRONTMATTER_DELIM = "---"

BODY_SECTIONS = ["Description", "Acceptance Criteria", "Constraints", "Notes"]


class Status(str, Enum):
    BACKLOG = "Backlog"
    READY = "Ready"
    CODING = "Coding"
    AWAITING_INPUT = "AwaitingInput"
    REVIEW = "Review"
    CHANGES_REQUESTED = "ChangesRequested"
    DONE = "Done"
    BLOCKED = "Blocked"


class Ticket(BaseModel):
    id: int
    title: str
    status: Status = Status.BACKLOG
    priority: str | None = None
    assignee: str | None = None
    reviewer: str | None = None
    depends_on: list[int] = Field(default_factory=list)
    sections: dict[str, str] = Field(default_factory=dict)
    review_iterations: int = 0

    @property
    def slug(self) -> str:
        return "-".join(
            part.lower() for part in self.title.split() if part.isalnum()
        )[:40] or "ticket"

    def to_markdown(self) -> str:
        frontmatter = {
            "id": self.id,
            "title": self.title,
            "status": self.status.value,
            "priority": self.priority,
            "assignee": self.assignee,
            "reviewer": self.reviewer,
            "depends_on": self.depends_on,
            "review_iterations": self.review_iterations,
        }
        body_parts = []
        for section in BODY_SECTIONS:
            body_parts.append(f"## {section}\n\n{self.sections.get(section, '').strip()}\n")
        body = "\n".join(body_parts)
        return (
            f"{FRONTMATTER_DELIM}\n"
            f"{yaml.safe_dump(frontmatter, sort_keys=False)}"
            f"{FRONTMATTER_DELIM}\n\n"
            f"{body}"
        )

    @classmethod
    def from_markdown(cls, text: str) -> "Ticket":
        if not text.startswith(FRONTMATTER_DELIM):
            raise ValueError("Ticket file missing frontmatter delimiter")
        _, rest = text.split(FRONTMATTER_DELIM, 1)
        frontmatter_text, body = rest.split(FRONTMATTER_DELIM, 1)
        frontmatter = yaml.safe_load(frontmatter_text) or {}

        sections: dict[str, str] = {}
        current_section = None
        current_lines: list[str] = []
        for line in body.splitlines():
            if line.startswith("## "):
                if current_section is not None:
                    sections[current_section] = "\n".join(current_lines).strip()
                current_section = line[3:].strip()
                current_lines = []
            else:
                current_lines.append(line)
        if current_section is not None:
            sections[current_section] = "\n".join(current_lines).strip()

        return cls(
            id=frontmatter["id"],
            title=frontmatter["title"],
            status=Status(frontmatter.get("status", Status.BACKLOG.value)),
            priority=frontmatter.get("priority"),
            assignee=frontmatter.get("assignee"),
            reviewer=frontmatter.get("reviewer"),
            depends_on=frontmatter.get("depends_on") or [],
            review_iterations=frontmatter.get("review_iterations", 0),
            sections=sections,
        )
