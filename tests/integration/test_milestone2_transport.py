"""Integration tests for Milestone 2: open boundaries, conservation, and limit cases."""

import pytest

from thermocity.config import load_config
from thermocity.simulation import run_simulation


def test_agent_conservation_and_no_collisions():
    cfg = load_config().with_overrides({"simulation": {"total_duration_s": 120.0, "transient_window_s": 0.0}})
    result = run_simulation(cfg, seed=2026)

    fc = result.final_counts
    assert fc["vehicles_entered"] > 0
    assert fc["pedestrians_entered"] > 0
    assert fc["vehicles_exited"] > 0
    assert fc["vehicles_present"] == fc["vehicles_entered"] - fc["vehicles_exited"]
    assert fc["pedestrians_present"] == fc["pedestrians_entered"] - fc["pedestrians_exited"]

    # Check no vehicle collisions and all pedestrians inside sidewalks in every snapshot
    min_center_sep = cfg.vehicle_idm.length_m + cfg.vehicle_idm.min_gap_m - 1e-4
    for snap in result.snapshots:
        by_lane = {}
        for v in snap["vehicles"]:
            by_lane.setdefault(v["lane_id"], []).append(v["s"])
        for lane_s in by_lane.values():
            lane_s_sorted = sorted(lane_s)
            for i in range(len(lane_s_sorted) - 1):
                assert lane_s_sorted[i + 1] - lane_s_sorted[i] >= min_center_sep

        for p in snap["pedestrians"]:
            if p["state"] == "crossing" and p["active_crossing_id"] is not None:
                cseg = result.geometry.crossings[p["active_crossing_id"]]
                clamped = cseg.clamp_to_crossing([p["x"], p["y"]])
                assert abs(clamped[0] - p["x"]) < 1e-6 and abs(clamped[1] - p["y"]) < 1e-6
            else:
                assert result.geometry.sidewalks.is_on_sidewalk([p["x"], p["y"]])


def test_limit_cases_zero_arrivals():
    base = load_config()
    # Zero vehicles
    cfg_no_veh = base.with_overrides(
        {
            "simulation": {"total_duration_s": 30.0, "transient_window_s": 0.0},
            "arrivals": {"vehicle_rate_per_approach_hz": {"N": 0.0, "S": 0.0, "E": 0.0, "W": 0.0}},
        }
    )
    res_no_veh = run_simulation(cfg_no_veh, seed=7)
    assert res_no_veh.final_counts["vehicles_entered"] == 0
    assert res_no_veh.final_counts["vehicles_present"] == 0

    # Zero pedestrians
    cfg_no_ped = base.with_overrides(
        {
            "simulation": {"total_duration_s": 30.0, "transient_window_s": 0.0},
            "arrivals": {"pedestrian_rate_per_portal_hz": {"NW": 0.0, "NE": 0.0, "SE": 0.0, "SW": 0.0}},
        }
    )
    res_no_ped = run_simulation(cfg_no_ped, seed=7)
    assert res_no_ped.final_counts["pedestrians_entered"] == 0
    assert res_no_ped.final_counts["pedestrians_present"] == 0

    # Neither
    cfg_empty = cfg_no_veh.with_overrides(
        {"arrivals": {"pedestrian_rate_per_portal_hz": {"NW": 0.0, "NE": 0.0, "SE": 0.0, "SW": 0.0}}}
    )
    res_empty = run_simulation(cfg_empty, seed=7)
    assert res_empty.final_counts == {
        "vehicles_entered": 0,
        "vehicles_exited": 0,
        "vehicles_present": 0,
        "pedestrians_entered": 0,
        "pedestrians_exited": 0,
        "pedestrians_present": 0,
    }


def test_reproducibility_same_seed_produces_identical_counts_and_snapshots():
    cfg = load_config().with_overrides({"simulation": {"total_duration_s": 60.0, "transient_window_s": 0.0}})
    r1 = run_simulation(cfg, seed=555)
    r2 = run_simulation(cfg, seed=555)
    assert r1.final_counts == r2.final_counts
    assert r1.stream_seeds == r2.stream_seeds
    assert len(r1.events) == len(r2.events)
    assert r1.snapshots[-1] == r2.snapshots[-1]
