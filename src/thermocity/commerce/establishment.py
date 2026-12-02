"""Commercial establishment state, size-dependent queue capacity, and accounting counters."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List

from thermocity.config import QUADRANTS, CommerceConfig


@dataclass
class EstablishmentState:
    """State of one corner commercial establishment with finite single-server queue."""

    establishment_id: str
    w: float
    w_ref_m2: float
    base_service_rate_hz: float
    base_queue_capacity: int
    revenue_per_purchase: float
    fixed_cost_per_s: float
    proportional_cost_per_s: float
    close_threshold_w: float
    is_open: bool = True

    in_service_ped_id: int | None = None
    waiting_queue: Deque[int] = field(default_factory=deque)

    # Cumulative lifecycle counts (strictly separated)
    destinations_chosen: int = 0
    physical_arrivals: int = 0
    queue_entries: int = 0
    purchases_completed: int = 0
    lost_demand: int = 0

    # Per-economic-block counters (reset every Delta T_e in Milestone 5)
    block_choices: int = 0
    block_arrivals: int = 0
    block_queue_entries: int = 0
    block_purchases_completed: int = 0
    block_lost_demand: int = 0

    queue_wait_times_s: List[float] = field(default_factory=list)
    service_times_s: List[float] = field(default_factory=list)

    @property
    def physical_area_m2(self) -> float:
        return self.w * self.w_ref_m2

    @property
    def capacity_k(self) -> int:
        """Total system capacity K_j(w_j) = max(1, ceil(K_0 * w_j)) including server."""
        return max(1, math.ceil(self.base_queue_capacity * self.w))

    @property
    def service_rate_mu(self) -> float:
        """Effective exponential service rate mu_j(w_j) = mu_0 * w_j [customers/s]."""
        return max(1e-9, self.base_service_rate_hz * self.w)

    @property
    def current_waiting_count(self) -> int:
        """Instantaneous number of customers waiting in line (excluding server)."""
        return len(self.waiting_queue)

    @property
    def current_occupancy(self) -> int:
        """Instantaneous total customers in store system (in service + waiting)."""
        return (1 if self.in_service_ped_id is not None else 0) + len(self.waiting_queue)

    @property
    def occupancy(self) -> int:
        """Alias for instantaneous current_occupancy."""
        return self.current_occupancy

    @property
    def cumulative_queue_entries(self) -> int:
        """Cumulative count of customers who entered the store queue."""
        return self.queue_entries

    @property
    def is_full(self) -> bool:
        return self.occupancy >= self.capacity_k

    @property
    def expected_queue_wait_s(self) -> float:
        """Instantaneous M/M/1/K completion estimate (n_j + 1) / mu_j."""
        return (self.occupancy + 1) / self.service_rate_mu

    def reset_block_counters(self) -> None:
        self.block_choices = 0
        self.block_arrivals = 0
        self.block_queue_entries = 0
        self.block_purchases_completed = 0
        self.block_lost_demand = 0


def build_establishments(cfg: CommerceConfig) -> Dict[str, EstablishmentState]:
    """Initialize all four corner establishments from CommerceConfig."""
    result: Dict[str, EstablishmentState] = {}
    for q in QUADRANTS:
        w_init = cfg.initial_size_w[q]
        is_open = w_init > cfg.close_threshold_w
        result[q] = EstablishmentState(
            establishment_id=q,
            w=w_init,
            w_ref_m2=cfg.w_ref_m2,
            base_service_rate_hz=cfg.base_service_rate_hz,
            base_queue_capacity=cfg.base_queue_capacity,
            revenue_per_purchase=cfg.revenue_per_purchase[q],
            fixed_cost_per_s=cfg.fixed_cost_per_s[q],
            proportional_cost_per_s=cfg.proportional_cost_per_s[q],
            close_threshold_w=cfg.close_threshold_w,
            is_open=is_open,
        )
    return result
