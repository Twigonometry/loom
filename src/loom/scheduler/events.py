"""EventBus: lightweight pub/sub for scheduler activity, persisted to .loom/logs/."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

EventCallback = Callable[["Event"], None]


@dataclass
class Event:
    type: str
    ticket_id: int | None = None
    data: dict = field(default_factory=dict)
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class EventBus:
    def __init__(self, log_path: Path | None = None):
        self.log_path = log_path
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._subscribers: list[EventCallback] = []
        self.events: list[Event] = []

    def subscribe(self, callback: EventCallback) -> None:
        self._subscribers.append(callback)

    def emit(self, event_type: str, ticket_id: int | None = None, **data) -> Event:
        event = Event(type=event_type, ticket_id=ticket_id, data=data)
        self.events.append(event)
        if self.log_path:
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(asdict(event)) + "\n")
        for callback in self._subscribers:
            callback(event)
        return event
