"""Unsignalized crossing gap prediction, hard feasibility check, logistic acceptance, and conflict proxies."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Tuple

from thermocity.agents.vehicle import Vehicle
from thermocity.config import GapAcceptanceConfig, IDMConfig, SignalsConfig
from thermocity.dynamics.signals import SignalState
from thermocity.geometry.crossings import CrossingSegment
from thermocity.geometry.road_network import Lane


@dataclass(frozen=True)
class GapEvaluation:
    """Result of evaluating available two-way vehicular gap at an unsignalized crossing."""

    gap_s: float
    t_cross_s: float
    critical_gap_s: float
    feasible: bool
    acceptance_prob: float
    ttc_proxy_s: float | None
    gap_signature: Tuple[int | None, ...]


def _kinematic_travel_time(dist: float, v: float, v0: float, a_max: float) -> float:
    """Minimum physical time to cover distance dist accelerating from v up to v0."""
    if dist <= 0.0:
        return 0.0
    v_eff = max(0.0, min(v, v0))
    if a_max <= 1e-6:
        return dist / max(v_eff, 0.1)
    t_acc = max(0.0, (v0 - v_eff) / a_max)
    d_acc = v_eff * t_acc + 0.5 * a_max * (t_acc ** 2)
    if dist <= d_acc:
        return (-v_eff + math.sqrt(v_eff * v_eff + 2.0 * a_max * dist)) / a_max
    return t_acc + (dist - d_acc) / max(v0, 0.1)


def predict_crossing_occupancy_intervals(
    crossing: CrossingSegment,
    vehicles_by_lane: Dict[str, List[Vehicle]],
    lanes: Dict[str, Lane],
    signal_state: SignalState,
    signals_cfg: SignalsConfig,
    idm_cfg: IDMConfig,
    horizon_s: float = 30.0,
) -> Tuple[List[Tuple[float, float]], float | None, Tuple[int | None, ...]]:
    """Predict union of vehicle occupancy intervals across ALL lanes crossed.

    Returns:
        merged_intervals: Sorted non-overlapping [(t_enter, t_exit), ...] within [0, horizon_s].
        ttc_proxy_s: Minimum time-to-collision proxy across approaching vehicles, or None.
        signature: Tuple identifying the nearest relevant vehicle per crossed lane.
    """
    raw_intervals: List[Tuple[float, float]] = []
    min_ttc: float | None = None
    nearest_ids: List[int | None] = []

    for lane_id in crossing.lanes_crossed:
        lane = lanes[lane_id]
        s_start, s_end = crossing.lane_conflict_s[lane_id]
        stop_active = signal_state.is_lane_stop_active(lane_id)
        t_release = signal_state.time_until_lane_green(lane_id, signals_cfg) if stop_active else 0.0

        nearest_upstream_id: int | None = None
        nearest_upstream_dist = float("inf")

        for veh in vehicles_by_lane[lane_id]:
            if veh.rear_s > s_end:
                continue  # Already cleared the crossing strip

            if veh.s >= s_start and veh.rear_s <= s_end:
                # Currently physically occupying the crossing strip
                t_enter = 0.0
                dist_to_clear = max(0.0, s_end - veh.rear_s)
                if veh.v < 0.2 and stop_active and veh.s <= lane.stop_line_s + 1.0:
                    t_exit = horizon_s
                else:
                    t_exit = _kinematic_travel_time(
                        dist_to_clear, max(veh.v, 0.5), veh.desired_speed, idm_cfg.max_accel_mps2
                    )
                raw_intervals.append((t_enter, min(horizon_s, max(0.05, t_exit))))
                nearest_upstream_id = veh.agent_id
                nearest_upstream_dist = 0.0
                min_ttc = 0.0
                continue

            # Vehicle is upstream of s_start
            dist_enter = s_start - veh.s
            dist_exit = s_end + veh.length_m - veh.s

            if dist_enter < nearest_upstream_dist:
                nearest_upstream_dist = dist_enter
                nearest_upstream_id = veh.agent_id

            # Simplified TTC proxy based on current kinematic speed
            if veh.v > 0.1 and not (stop_active and veh.s <= lane.stop_line_s < s_start):
                ttc_lane = dist_enter / veh.v
                if min_ttc is None or ttc_lane < min_ttc:
                    min_ttc = ttc_lane

            if stop_active and veh.s <= lane.stop_line_s < s_start:
                # Held upstream by red light; earliest arrival is after green resumes
                dist_after_stop = s_start - lane.stop_line_s
                t_from_stop = _kinematic_travel_time(
                    dist_after_stop, 0.0, veh.desired_speed, idm_cfg.max_accel_mps2
                )
                t_enter = t_release + t_from_stop
                t_exit = t_release + _kinematic_travel_time(
                    s_end + veh.length_m - lane.stop_line_s, 0.0, veh.desired_speed, idm_cfg.max_accel_mps2
                )
            else:
                t_enter = _kinematic_travel_time(
                    dist_enter, veh.v, veh.desired_speed, idm_cfg.max_accel_mps2
                )
                t_exit = _kinematic_travel_time(
                    dist_exit, veh.v, veh.desired_speed, idm_cfg.max_accel_mps2
                )

            if t_enter <= horizon_s:
                raw_intervals.append((max(0.0, t_enter), min(horizon_s, max(t_enter + 0.05, t_exit))))

        nearest_ids.append(nearest_upstream_id)

    if not raw_intervals:
        return [], min_ttc, tuple(nearest_ids)

    raw_intervals.sort(key=lambda iv: iv[0])
    merged: List[Tuple[float, float]] = [raw_intervals[0]]
    for start, end in raw_intervals[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))

    return merged, min_ttc, tuple(nearest_ids)


def evaluate_unsignalized_gap(
    crossing: CrossingSegment,
    ped_desired_speed: float,
    ped_gap_margin_h: float,
    vehicles_by_lane: Dict[str, List[Vehicle]],
    lanes: Dict[str, Lane],
    signal_state: SignalState,
    signals_cfg: SignalsConfig,
    idm_cfg: IDMConfig,
    gap_cfg: GapAcceptanceConfig,
    horizon_s: float = 30.0,
) -> GapEvaluation:
    """Evaluate gap feasibility and logistic acceptance probability for an unsignalized crossing."""
    t_cross = crossing.length_m / ped_desired_speed + gap_cfg.clear_margin_s
    g_crit = t_cross + ped_gap_margin_h

    merged, ttc_proxy, sig = predict_crossing_occupancy_intervals(
        crossing=crossing,
        vehicles_by_lane=vehicles_by_lane,
        lanes=lanes,
        signal_state=signal_state,
        signals_cfg=signals_cfg,
        idm_cfg=idm_cfg,
        horizon_s=horizon_s,
    )

    if not merged:
        available_gap = horizon_s
    elif merged[0][0] <= 1e-6:
        # Crossing strip is currently occupied by a vehicle
        available_gap = 0.0
    else:
        available_gap = merged[0][0]

    feasible = available_gap >= (t_cross + gap_cfg.safe_margin_s)
    if not feasible:
        p_acc = 0.0
    else:
        exponent = -(available_gap - g_crit) / gap_cfg.logistic_scale_s
        if exponent < -60.0:
            exponent = -60.0
        elif exponent > 60.0:
            exponent = 60.0
        p_acc = 1.0 / (1.0 + math.exp(exponent))

    return GapEvaluation(
        gap_s=available_gap,
        t_cross_s=t_cross,
        critical_gap_s=g_crit,
        feasible=feasible,
        acceptance_prob=p_acc,
        ttc_proxy_s=ttc_proxy,
        gap_signature=sig,
    )
