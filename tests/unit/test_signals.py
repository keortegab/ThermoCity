"""Unit tests for the 90-second fixed protected signal controller."""

import numpy as np

from thermocity.config import load_config
from thermocity.dynamics.signals import evaluate_signal_state


def test_signal_cycle_phases_and_mutual_exclusion():
    cfg = load_config().signals
    assert np.isclose(cfg.cycle_duration_s, 90.0)

    samples = [
        (0.0, "NS_GREEN", True, False, False),
        (29.9, "NS_GREEN", True, False, False),
        (30.0, "NS_CLEARANCE", False, False, False),
        (33.0, "EW_GREEN", False, True, False),
        (63.0, "EW_CLEARANCE", False, False, False),
        (66.0, "PED_GREEN", False, False, True),
        (84.0, "PED_CLEARANCE", False, False, False),
        (90.0, "NS_GREEN", True, False, False),
    ]
    for t, expected_phase, ns_green, ew_green, ped_green in samples:
        st = evaluate_signal_state(t, cfg)
        assert st.phase_name == expected_phase
        assert st.lane_green["NB"] is ns_green
        assert st.lane_green["SB"] is ns_green
        assert st.lane_green["EB"] is ew_green
        assert st.lane_green["WB"] is ew_green
        assert st.pedestrian_green is ped_green
        # Mutual exclusion invariants
        assert not (st.lane_green["NB"] and st.lane_green["EB"])
        assert not (st.pedestrian_green and any(st.lane_green.values()))


def test_time_until_lane_green_calculations():
    cfg = load_config().signals
    st_ns = evaluate_signal_state(10.0, cfg)
    assert np.isclose(st_ns.time_until_lane_green("NB", cfg), 0.0)
    assert np.isclose(st_ns.time_until_lane_green("EB", cfg), 23.0)

    st_ped = evaluate_signal_state(70.0, cfg)
    assert np.isclose(st_ped.time_until_lane_green("NB", cfg), 20.0)
    assert np.isclose(st_ped.time_until_lane_green("EB", cfg), 53.0)
