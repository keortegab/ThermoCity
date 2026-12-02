"""Transport engineering observables: per-lane density, section flow, queue length, and speeds."""

from __future__ import annotations

from typing import Dict, List, Sequence

import numpy as np

from thermocity.agents.vehicle import Vehicle
from thermocity.geometry.road_network import Lane


def compute_lane_densities(
    vehicles_by_lane: Dict[str, List[Vehicle]],
    lanes: Dict[str, Lane],
) -> Dict[str, float]:
    """Compute conventional longitudinal lane density k_l = N_l / L_l [veh / m / lane]."""
    return {
        lane_id: len(vehicles_by_lane[lane_id]) / lanes[lane_id].length_m
        for lane_id in lanes
    }


def compute_lane_queue_lengths(
    vehicles_by_lane: Dict[str, List[Vehicle]],
    lanes: Dict[str, Lane],
    speed_threshold_mps: float = 0.5,
) -> Dict[str, int]:
    """Count vehicles queued upstream of stop line with speed < speed_threshold_mps."""
    return {
        lane_id: sum(
            1
            for veh in vehicles_by_lane[lane_id]
            if veh.s <= lanes[lane_id].stop_line_s + 0.5 and veh.v < speed_threshold_mps
        )
        for lane_id in lanes
    }


def compute_mean_vehicle_speed(vehicles_by_lane: Dict[str, List[Vehicle]]) -> float | None:
    """Compute instantaneous mean vehicular speed [m/s], or None if no vehicles present."""
    speeds = [veh.v for vehs in vehicles_by_lane.values() for veh in vehs]
    if not speeds:
        return None
    return float(np.mean(speeds))


def compute_section_flow_from_crossings(
    passage_times: Sequence[float],
    t_end: float,
    window_s: float,
) -> float:
    """Compute vehicular section flow q = N_passages / window_s [veh / s / lane]."""
    if window_s <= 0.0:
        raise ValueError("window_s must be positive")
    t_start = max(0.0, t_end - window_s)
    eff_window = t_end - t_start
    if eff_window <= 0.0:
        return 0.0
    count = sum(1 for t in passage_times if t_start < t <= t_end)
    return count / eff_window
