"""Mutable simulation state container and lightweight spatial snapshots."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Deque, Dict, List, Set

from thermocity.agents.pedestrian import Pedestrian
from thermocity.agents.vehicle import Vehicle
from thermocity.commerce.accounting import EconomicBlockRecord
from thermocity.commerce.establishment import EstablishmentState
from thermocity.dynamics.signals import SignalState
from thermocity.simulation.events import EventLog


@dataclass
class AgentAccounting:
    """Exact conservation counters: present == initial + entered - exited."""

    initial_vehicles: int = 0
    vehicles_entered: int = 0
    vehicles_exited: int = 0
    initial_pedestrians: int = 0
    pedestrians_entered: int = 0
    pedestrians_exited: int = 0

    def expected_vehicles(self) -> int:
        return self.initial_vehicles + self.vehicles_entered - self.vehicles_exited

    def expected_pedestrians(self) -> int:
        return self.initial_pedestrians + self.pedestrians_entered - self.pedestrians_exited


@dataclass
class CrossingStats:
    """Aggregated crossing and conflict indicator counters."""

    signalized_crossings: int = 0
    unsignalized_crossings: int = 0
    gaps_offered: int = 0
    gaps_accepted: int = 0
    gaps_rejected: int = 0
    gaps_infeasible: int = 0
    pedestrian_wait_times_s: List[float] = field(default_factory=list)
    pedestrian_crossing_times_s: List[float] = field(default_factory=list)
    ttc_proxies_s: List[float] = field(default_factory=list)
    pet_proxies_s: List[float] = field(default_factory=list)


@dataclass
class SimulationState:
    """Complete dynamic state of the urban intersection simulation."""

    time_s: float = 0.0
    step_idx: int = 0
    signal_state: SignalState | None = None
    vehicles_by_lane: Dict[str, List[Vehicle]] = field(
        default_factory=lambda: {"NB": [], "SB": [], "EB": [], "WB": []}
    )
    pending_vehicle_spawns: Dict[str, int] = field(
        default_factory=lambda: {"N": 0, "S": 0, "E": 0, "W": 0}
    )
    pedestrians: List[Pedestrian] = field(default_factory=list)
    pedestrians_by_id: Dict[int, Pedestrian] = field(default_factory=dict)
    establishments: Dict[str, EstablishmentState] = field(default_factory=dict)
    economic_history: List[EconomicBlockRecord] = field(default_factory=list)
    observable_series: List[Dict[str, Any]] = field(default_factory=list)
    section_passage_times: Dict[str, Deque[float]] = field(
        default_factory=lambda: {"NB": deque(), "SB": deque(), "EB": deque(), "WB": deque()}
    )
    no_open_alternative_exits: int = 0
    veh_in_crossing: Dict[str, Set[int]] = field(default_factory=dict)
    last_veh_exit_crossing: Dict[str, float] = field(default_factory=dict)
    last_ped_exit_crossing: Dict[str, float] = field(default_factory=dict)
    crossing_stats: CrossingStats = field(default_factory=CrossingStats)
    accounting: AgentAccounting = field(default_factory=AgentAccounting)
    event_log: EventLog = field(default_factory=EventLog)
    snapshots: List[Dict[str, Any]] = field(default_factory=list)
    next_agent_id: int = 1

    def allocate_agent_id(self) -> int:
        aid = self.next_agent_id
        self.next_agent_id += 1
        return aid

    @property
    def total_vehicles_present(self) -> int:
        return sum(len(vehs) for vehs in self.vehicles_by_lane.values())

    @property
    def total_pedestrians_present(self) -> int:
        return len(self.pedestrians)
