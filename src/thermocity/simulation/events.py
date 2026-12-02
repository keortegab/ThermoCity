"""Structured event logging for agent lifecycle, crossings, commerce, and economics."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass(frozen=True)
class SimulationEvent:
    """Immutable record of a discrete simulation event."""

    time_s: float
    event_type: str
    agent_id: int | None = None
    agent_type: str | None = None
    details: Dict[str, Any] = field(default_factory=dict)


class EventLog:
    """Append-only event log for traceability and accounting checks."""

    def __init__(self) -> None:
        self._events: List[SimulationEvent] = []

    def record(
        self,
        time_s: float,
        event_type: str,
        agent_id: int | None = None,
        agent_type: str | None = None,
        **details: Any,
    ) -> None:
        self._events.append(
            SimulationEvent(
                time_s=round(time_s, 6),
                event_type=event_type,
                agent_id=agent_id,
                agent_type=agent_type,
                details=details,
            )
        )

    @property
    def events(self) -> List[SimulationEvent]:
        return self._events

    def count_by_type(self, event_type: str) -> int:
        return sum(1 for e in self._events if e.event_type == event_type)
