"""Unit tests for two-way unsignalized gap prediction and logistic acceptance."""

from thermocity.agents.vehicle import Vehicle
from thermocity.config import load_config
from thermocity.dynamics.gap_acceptance import evaluate_unsignalized_gap
from thermocity.dynamics.signals import evaluate_signal_state
from thermocity.geometry import build_intersection_geometry


def test_unsignalized_gap_checks_both_opposing_lanes():
    cfg = load_config()
    geom = build_intersection_geometry(cfg.geometry)
    crossing = geom.crossings["desire_N"]
    # Evaluate during NS_GREEN so NB and SB vehicles proceed unimpeded
    sig = evaluate_signal_state(5.0, cfg.signals)

    # NB lane is empty, but SB lane has a vehicle 2.0 s upstream of desire_N (s_start=29.0)
    veh_sb = Vehicle(
        agent_id=1,
        approach="N",
        lane_id="SB",
        s=9.0,  # 20 m upstream of s=29.0 at 10 m/s -> 2.0 s away
        v=10.0,
        accel=0.0,
        desired_speed=10.0,
        length_m=4.5,
        entry_time=0.0,
    )
    res = evaluate_unsignalized_gap(
        crossing=crossing,
        ped_desired_speed=1.3,
        ped_gap_margin_h=1.0,
        vehicles_by_lane={"NB": [], "SB": [veh_sb], "EB": [], "WB": []},
        lanes=geom.lanes,
        signal_state=sig,
        signals_cfg=cfg.signals,
        idm_cfg=cfg.vehicle_idm,
        gap_cfg=cfg.gap_acceptance,
    )
    assert res.gap_s < 2.2
    assert not res.feasible
    assert res.acceptance_prob == 0.0
    assert res.ttc_proxy_s is not None and res.ttc_proxy_s < 2.5


def test_gap_acceptance_monotonic_and_hard_feasibility_enforced():
    cfg = load_config()
    geom = build_intersection_geometry(cfg.geometry)
    crossing = geom.crossings["desire_S"]
    sig = evaluate_signal_state(5.0, cfg.signals)

    # Vehicle at s=0 on NB (s_start = 29.0) at 10 m/s -> ~2.9 s gap (infeasible since T_cross = 6.5/1.3+0.5=5.5)
    veh_close = Vehicle(1, "S", "NB", s=0.0, v=10.0, accel=0.0, desired_speed=10.0, length_m=4.5, entry_time=0.0)
    res_infeasible = evaluate_unsignalized_gap(
        crossing, 1.3, 1.0, {"NB": [veh_close], "SB": [], "EB": [], "WB": []},
        geom.lanes, sig, cfg.signals, cfg.vehicle_idm, cfg.gap_acceptance
    )
    assert not res_infeasible.feasible
    assert res_infeasible.acceptance_prob == 0.0

    # Slower approaching vehicle -> larger feasible gap -> positive logistic probability
    veh_far = Vehicle(2, "S", "NB", s=0.0, v=4.0, accel=0.0, desired_speed=4.0, length_m=4.5, entry_time=0.0)
    res_moderate = evaluate_unsignalized_gap(
        crossing, 1.3, 1.0, {"NB": [veh_far], "SB": [], "EB": [], "WB": []},
        geom.lanes, sig, cfg.signals, cfg.vehicle_idm, cfg.gap_acceptance
    )
    res_empty = evaluate_unsignalized_gap(
        crossing, 1.3, 1.0, {"NB": [], "SB": [], "EB": [], "WB": []},
        geom.lanes, sig, cfg.signals, cfg.vehicle_idm, cfg.gap_acceptance
    )
    assert res_moderate.feasible
    assert res_empty.feasible
    assert 0.0 < res_moderate.acceptance_prob < res_empty.acceptance_prob <= 1.0

    # Larger individual margin h_i decreases acceptance probability
    res_cautious = evaluate_unsignalized_gap(
        crossing, 1.3, 2.0, {"NB": [veh_far], "SB": [], "EB": [], "WB": []},
        geom.lanes, sig, cfg.signals, cfg.vehicle_idm, cfg.gap_acceptance
    )
    assert res_cautious.acceptance_prob < res_moderate.acceptance_prob
