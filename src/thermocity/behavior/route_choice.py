"""Generalized route cost calculation, normalized inclusive cost, and logit route choice."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List

import numpy as np

from thermocity.config import ThermoCityConfig
from thermocity.geometry.crossings import CrossingSegment
from thermocity.geometry.intersection import IntersectionGeometry


@dataclass(frozen=True)
class RouteOption:
    """Feasible pedestrian route with decomposed generalized travel cost in seconds."""

    route_id: str
    portal_id: str
    establishment_id: str
    waypoints: List[str]
    walk_length_m: float
    crossing_ids: List[str]
    walk_time_s: float
    expected_signal_wait_s: float
    expected_gap_wait_s: float
    expected_queue_wait_s: float
    total_cost_s: float


def expected_signal_delay_s(
    config: ThermoCityConfig,
    crossing_length_m: float,
    ped_v0: float,
) -> float:
    """Expected waiting time [s] for random arrival at a fixed-cycle signalized crosswalk."""
    sig = config.signals
    cycle = sig.cycle_duration_s
    t_cross_req = crossing_length_m / max(ped_v0, 0.1) + config.gap_acceptance.clear_margin_s
    unusable_tail = max(0.0, t_cross_req - sig.pedestrian_clearance_s)
    g_eff = max(0.5, sig.pedestrian_green_s - unusable_tail)
    red_eff = max(0.0, cycle - g_eff)
    return (red_eff * red_eff) / (2.0 * cycle)


def expected_unsignalized_gap_delay_s(
    crossing: CrossingSegment,
    ped_v0: float,
    ped_h: float,
    config: ThermoCityConfig,
    geometry: IntersectionGeometry,
) -> float:
    """Expected waiting time [s] at a two-way unsignalized crossing (Adams/Tanner delay + configured penalty)."""
    total_opp_rate = 0.0
    for lane_id in crossing.lanes_crossed:
        approach = geometry.lanes[lane_id].approach
        total_opp_rate += config.arrivals.vehicle_rate_per_approach_hz[approach]

    t_cross = crossing.length_m / max(ped_v0, 0.1) + config.gap_acceptance.clear_margin_s
    g_eff = max(t_cross + ped_h, t_cross + config.gap_acceptance.safe_margin_s)

    if total_opp_rate <= 1e-9:
        delay = 0.0
    else:
        theta = total_opp_rate * g_eff
        if theta > 10.0:
            delay = 300.0
        else:
            delay = min(300.0, (math.exp(theta) - 1.0 - theta) / total_opp_rate)

    return delay + config.choice.unsignalized_penalty_s


def build_route_options(
    portal_id: str,
    establishment_id: str,
    ped_v0: float,
    ped_h: float,
    expected_queue_wait_s: float,
    geometry: IntersectionGeometry,
    config: ThermoCityConfig,
) -> List[RouteOption]:
    """Enumerate feasible routes from portal_id to establishment_id with generalized costs in seconds."""
    origin_node = f"portal_{portal_id}"
    target_node = f"store_{establishment_id}"
    raw_paths = geometry.graph.enumerate_routes(
        origin_node=origin_node,
        target_node=target_node,
        allow_unsignalized=config.gap_acceptance.enable_unsignalized_crossings,
        max_crossings=2,
        max_length_factor=1.65,
    )

    options: List[RouteOption] = []
    for idx, path in enumerate(raw_paths):
        edges = geometry.graph.route_edges(path)
        walk_len = sum(e.length_m for e in edges)
        walk_time = walk_len / max(ped_v0, 0.1)

        sig_wait = 0.0
        gap_wait = 0.0
        crossing_ids: List[str] = []
        for edge in edges:
            if edge.crossing_id is None:
                continue
            crossing_ids.append(edge.crossing_id)
            cseg = geometry.crossings[edge.crossing_id]
            if cseg.kind == "signalized":
                sig_wait += expected_signal_delay_s(config, cseg.length_m, ped_v0)
            else:
                gap_wait += expected_unsignalized_gap_delay_s(cseg, ped_v0, ped_h, config, geometry)

        total_cost = walk_time + sig_wait + gap_wait + expected_queue_wait_s
        route_tag = "+".join(crossing_ids) if crossing_ids else "direct"
        options.append(
            RouteOption(
                route_id=f"{portal_id}->{establishment_id}:{route_tag}#{idx}",
                portal_id=portal_id,
                establishment_id=establishment_id,
                waypoints=path,
                walk_length_m=walk_len,
                crossing_ids=crossing_ids,
                walk_time_s=walk_time,
                expected_signal_wait_s=sig_wait,
                expected_gap_wait_s=gap_wait,
                expected_queue_wait_s=expected_queue_wait_s,
                total_cost_s=total_cost,
            )
        )
    return options


def normalized_inclusive_cost(route_costs_s: List[float], beta: float) -> float:
    """Compute normalized inclusive cost C*_ij avoiding artificial multiplicity bias.

    C*_ij = -(1/beta) * ln( (1/|R_ij|) * sum_r exp(-beta * C_ijr) )
    with continuous limit C*_ij = mean(C_ijr) as beta -> 0.
    """
    if not route_costs_s:
        raise ValueError("route_costs_s must be non-empty")
    if beta <= 1e-12:
        return float(sum(route_costs_s) / len(route_costs_s))

    c_min = min(route_costs_s)
    mean_exp = sum(math.exp(-beta * (c - c_min)) for c in route_costs_s) / len(route_costs_s)
    return float(c_min - (1.0 / beta) * math.log(mean_exp))


def route_choice_probabilities(route_costs_s: List[float], beta: float) -> np.ndarray:
    """Compute conditional logit probabilities P(r | i, j) = exp(-beta C_ijr) / sum_s exp(-beta C_ijs)."""
    n = len(route_costs_s)
    if n == 0:
        raise ValueError("route_costs_s must be non-empty")
    if beta <= 1e-12:
        return np.full(n, 1.0 / n, dtype=float)

    costs = np.asarray(route_costs_s, dtype=float)
    scaled = -beta * (costs - float(np.min(costs)))
    weights = np.exp(scaled)
    return weights / float(np.sum(weights))
