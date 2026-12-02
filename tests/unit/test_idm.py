"""Verification tests for IDM vehicular dynamics and numerical safety."""

import numpy as np

from thermocity.agents.vehicle import Vehicle
from thermocity.config import load_config
from thermocity.dynamics.idm import step_lane_vehicles


def test_free_vehicle_converges_to_desired_speed():
    cfg = load_config().vehicle_idm
    veh = Vehicle(
        agent_id=1,
        approach="S",
        lane_id="NB",
        s=0.0,
        v=0.0,
        accel=0.0,
        desired_speed=11.1,
        length_m=cfg.length_m,
        entry_time=0.0,
    )
    dt = 0.05
    for _ in range(int(40.0 / dt)):
        step_lane_vehicles([veh], stop_line_s=54.25, stop_active=False, cfg=cfg, dt_s=dt)

    assert np.isclose(veh.v, 11.1, atol=0.05)


def test_following_vehicle_slows_behind_slow_leader_without_overlap():
    cfg = load_config().vehicle_idm
    leader = Vehicle(1, "S", "NB", s=30.0, v=4.0, accel=0.0, desired_speed=4.0, length_m=cfg.length_m, entry_time=0.0)
    follower = Vehicle(2, "S", "NB", s=10.0, v=12.0, accel=0.0, desired_speed=12.0, length_m=cfg.length_m, entry_time=0.0)

    dt = 0.05
    min_gap_observed = float("inf")
    for _ in range(int(20.0 / dt)):
        step_lane_vehicles([leader, follower], stop_line_s=500.0, stop_active=False, cfg=cfg, dt_s=dt)
        gap = leader.rear_s - follower.s
        min_gap_observed = min(min_gap_observed, gap)
        assert gap >= cfg.min_gap_m - 1e-6

    assert min_gap_observed >= cfg.min_gap_m - 1e-6
    assert follower.v < 6.0


def test_red_stop_line_prevents_invasion():
    cfg = load_config().vehicle_idm
    veh = Vehicle(1, "S", "NB", s=10.0, v=11.1, accel=0.0, desired_speed=11.1, length_m=cfg.length_m, entry_time=0.0)
    stop_line_s = 54.25
    dt = 0.05
    for _ in range(int(20.0 / dt)):
        step_lane_vehicles([veh], stop_line_s=stop_line_s, stop_active=True, cfg=cfg, dt_s=dt)
        assert veh.s <= stop_line_s + 1e-6

    assert veh.v < 0.05
    assert np.isclose(veh.s, stop_line_s, atol=0.5)


def test_idm_timestep_convergence():
    cfg = load_config().vehicle_idm

    def run_for_dt(dt: float) -> tuple[float, float]:
        veh = Vehicle(1, "S", "NB", s=0.0, v=2.0, accel=0.0, desired_speed=11.1, length_m=cfg.length_m, entry_time=0.0)
        steps = int(round(10.0 / dt))
        for _ in range(steps):
            step_lane_vehicles([veh], stop_line_s=500.0, stop_active=False, cfg=cfg, dt_s=dt)
        return veh.s, veh.v

    s_coarse, v_coarse = run_for_dt(0.05)
    s_fine, v_fine = run_for_dt(0.01)
    assert abs(s_coarse - s_fine) < 0.05
    assert abs(v_coarse - v_fine) < 0.02
