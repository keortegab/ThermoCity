"""Vehicle agent state representation."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Vehicle:
    """Microscopic vehicle agent moving longitudinally along a single lane."""

    agent_id: int
    approach: str
    lane_id: str
    s: float  # Front bumper longitudinal coordinate along lane [0, lane_length]
    v: float  # Longitudinal speed [m/s], v >= 0
    accel: float  # Longitudinal acceleration [m/s^2]
    desired_speed: float  # Desired free-flow speed v0 [m/s]
    length_m: float  # Vehicle physical length [m]
    entry_time: float  # Simulation time when vehicle entered the lane [s]
    exit_time: float | None = None
    state: str = "driving"  # "driving" | "stopped" | "exited"

    @property
    def rear_s(self) -> float:
        """Longitudinal coordinate of rear bumper."""
        return self.s - self.length_m
