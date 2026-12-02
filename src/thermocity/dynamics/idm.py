"""Intelligent Driver Model (IDM) longitudinal vehicular dynamics."""

from __future__ import annotations

from typing import List

from thermocity.agents.vehicle import Vehicle
from thermocity.config import IDMConfig


def idm_acceleration(
    v: float,
    v0: float,
    s_gap: float | None,
    delta_v: float,
    cfg: IDMConfig,
) -> float:
    """Compute IDM longitudinal acceleration [m/s^2].

    Args:
        v: Current vehicle speed [m/s].
        v0: Vehicle desired speed [m/s].
        s_gap: Net bumper-to-bumper gap to leader [m], or None if free-flow.
        delta_v: Approach rate v - v_leader [m/s].
        cfg: IDM parameter configuration.
    """
    a = cfg.max_accel_mps2
    b = cfg.comfortable_decel_mps2
    free_term = 1.0 - (max(0.0, v) / v0) ** cfg.delta

    if s_gap is None:
        return a * free_term

    s_eff = max(1e-3, s_gap)
    interaction_vel = v * cfg.headway_time_s + (v * delta_v) / (2.0 * (a * b) ** 0.5)
    s_star = cfg.min_gap_m + max(0.0, interaction_vel)
    return a * (free_term - (s_star / s_eff) ** 2)


def step_lane_vehicles(
    vehicles: List[Vehicle],
    stop_line_s: float,
    stop_active: bool,
    cfg: IDMConfig,
    dt_s: float,
) -> None:
    """Advance all vehicles in a single lane by dt_s using safe ballistic IDM integration.

    Vehicles are sorted from furthest downstream (largest s) to furthest upstream.
    Red/clearance signal states act as a stationary virtual leader at stop_line_s for
    vehicles whose front bumper has not yet passed stop_line_s.
    """
    if not vehicles:
        return

    vehicles.sort(key=lambda veh: veh.s, reverse=True)

    # First compute accelerations from current snapshot (synchronous state)
    accels: List[float] = []
    for idx, veh in enumerate(vehicles):
        leader = vehicles[idx - 1] if idx > 0 else None

        # Candidate 1: physical leader ahead
        phys_gap: float | None = None
        phys_dv = 0.0
        if leader is not None:
            phys_gap = leader.rear_s - veh.s
            phys_dv = veh.v - leader.v

        # Candidate 2: virtual stationary leader at stop line if signal is red/clearance
        virt_gap: float | None = None
        virt_dv = veh.v
        if stop_active and veh.s <= stop_line_s + 1e-6:
            # Virtual gap includes min_gap_m so equilibrium v=0 sits cleanly at s == stop_line_s
            virt_gap = max(1e-3, (stop_line_s - veh.s) + cfg.min_gap_m)

        if phys_gap is not None and virt_gap is not None:
            if virt_gap < phys_gap:
                gap, dv = virt_gap, virt_dv
            else:
                gap, dv = phys_gap, phys_dv
        elif phys_gap is not None:
            gap, dv = phys_gap, phys_dv
        elif virt_gap is not None:
            gap, dv = virt_gap, virt_dv
        else:
            gap, dv = None, 0.0

        accel = idm_acceleration(veh.v, veh.desired_speed, gap, dv, cfg)
        # Bound extreme braking deceleration numerically while staying responsive
        accel = max(-4.0 * cfg.comfortable_decel_mps2, min(cfg.max_accel_mps2, accel))
        accels.append(accel)

    # Integrate from leader to trailing vehicles so anti-overlap constraints use updated leader s
    for idx, veh in enumerate(vehicles):
        accel = accels[idx]
        v_old = veh.v
        v_raw = v_old + accel * dt_s
        if v_raw <= 0.0:
            if accel < -1e-9 and v_old > 0.0:
                t_stop = min(dt_s, -v_old / accel)
                ds = 0.5 * v_old * t_stop
            else:
                ds = 0.0
            v_new = 0.0
        else:
            v_new = v_raw
            ds = 0.5 * (v_old + v_new) * dt_s

        s_new = veh.s + ds

        # Hard geometric safety guards: never collide with leader or invade red stop line
        if idx > 0:
            leader = vehicles[idx - 1]
            max_s_leader = leader.rear_s - cfg.min_gap_m
            if s_new > max_s_leader:
                s_new = max(veh.s, max_s_leader)
                v_new = min(v_new, leader.v)

        if stop_active and veh.s <= stop_line_s + 1e-6 and s_new > stop_line_s:
            s_new = stop_line_s
            v_new = 0.0

        veh.s = s_new
        veh.v = max(0.0, v_new)
        veh.accel = accel
        veh.state = "stopped" if veh.v < 0.05 else "driving"
