"""Pedestrian agent state representation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

import numpy as np


@dataclass
class Pedestrian:
    """Microscopic pedestrian agent navigating the 2D sidewalk and crossing network."""

    agent_id: int
    portal_id: str
    position: np.ndarray
    velocity: np.ndarray
    desired_speed: float
    gap_margin_h: float
    radius: float
    waypoints: List[str] = field(default_factory=list)
    waypoint_idx: int = 1
    state: str = "walking"  # walking | waiting_signal | waiting_gap | crossing | in_queue | in_service | exiting | exited | lost_demand
    destination_id: str | None = None
    route_id: str | None = None
    active_crossing_id: str | None = None
    entry_time: float = 0.0
    exit_time: float | None = None
    wait_start_time: float | None = None
    total_wait_time_s: float = 0.0
    crossing_start_time: float | None = None
    last_gap_signature: tuple[int | None, ...] | None = None
    arrival_at_store_time: float | None = None
    service_end_time: float | None = None

    @property
    def speed(self) -> float:
        return float(np.linalg.norm(self.velocity))

    @property
    def current_target_node(self) -> str | None:
        if self.waypoint_idx < len(self.waypoints):
            return self.waypoints[self.waypoint_idx]
        return None
