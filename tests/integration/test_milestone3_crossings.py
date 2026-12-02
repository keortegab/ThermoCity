"""Integration tests for Milestone 3: signal compliance, gap acceptance, conflict proxies, and safety."""

from thermocity.config import load_config
from thermocity.dynamics.signals import evaluate_signal_state
from thermocity.simulation import run_simulation


def test_signal_compliance_and_zero_incompatible_crossings():
    cfg = load_config().with_overrides(
        {
            "simulation": {"total_duration_s": 360.0, "transient_window_s": 0.0},
            "arrivals": {
                "vehicle_rate_per_approach_hz": {"N": 0.15, "S": 0.15, "E": 0.15, "W": 0.15},
                "pedestrian_rate_per_portal_hz": {"NW": 0.10, "NE": 0.10, "SE": 0.10, "SW": 0.10},
            },
        }
    )
    result = run_simulation(cfg, seed=31415)
    geom = result.geometry

    # 1. Every signalized crossing started strictly during PED_GREEN
    sig_starts = [
        ev for ev in result.events
        if ev.event_type == "crossing_started" and ev.details.get("kind") == "signalized"
    ]
    assert len(sig_starts) > 0
    for ev in sig_starts:
        sig_state = evaluate_signal_state(ev.time_s, cfg.signals)
        assert sig_state.pedestrian_green, f"Signalized crossing started during {sig_state.phase_name}"

    # 2. Check snapshots for vehicle/pedestrian non-overlap and signal stop compliance
    road_half = cfg.geometry.road_half_width_m
    min_veh_center_sep = cfg.vehicle_idm.length_m + cfg.vehicle_idm.min_gap_m - 1e-4

    for snap in result.snapshots:
        by_lane = {}
        for v in snap["vehicles"]:
            by_lane.setdefault(v["lane_id"], []).append(v)

        # No vehicle-vehicle collisions
        for lane_id, vehs in by_lane.items():
            vehs_sorted = sorted(vehs, key=lambda x: x["s"])
            for i in range(len(vehs_sorted) - 1):
                assert vehs_sorted[i + 1]["s"] - vehs_sorted[i]["s"] >= min_veh_center_sep

            # During PED_GREEN, no vehicle may be inside the intersection box or signalized crosswalks
            if snap["pedestrian_green"]:
                for v in vehs:
                    s = v["s"]
                    rear_s = s - cfg.vehicle_idm.length_m
                    assert not (s > geom.lanes[lane_id].stop_line_s + 0.05 and rear_s < 65.25), (
                        f"Vehicle {v['agent_id']} inside intersection during PED_GREEN at t={snap['time_s']}"
                    )

        # Check no vehicle physically shares a crossing zone with a crossing pedestrian in the same lane band
        for p in snap["pedestrians"]:
            if p["state"] == "crossing" and p["active_crossing_id"] is not None:
                cseg = geom.crossings[p["active_crossing_id"]]
                for lane_id in cseg.lanes_crossed:
                    c_start, c_end = cseg.lane_conflict_s[lane_id]
                    for v in by_lane.get(lane_id, []):
                        v_rear = v["s"] - cfg.vehicle_idm.length_m
                        veh_in_strip = (v["s"] >= c_start) and (v_rear <= c_end)
                        if veh_in_strip:
                            # Ensure pedestrian is not inside that lane's physical width
                            lane_center = geom.lanes[lane_id].start_pos[0] if cseg.axis_crossed == "NS" else geom.lanes[lane_id].start_pos[1]
                            ped_coord = p["x"] if cseg.axis_crossed == "NS" else p["y"]
                            assert abs(ped_coord - lane_center) > (0.5 * cfg.geometry.lane_width_m - 0.5), (
                                f"Conflict overlap at {cseg.crossing_id} t={snap['time_s']}"
                            )
            else:
                assert geom.sidewalks.is_on_sidewalk([p["x"], p["y"]])

    # 3. Verify gap acceptance and conflict proxy accounting
    cs = result.crossing_stats
    assert cs.signalized_crossings > 0
    assert cs.unsignalized_crossings > 0
    assert cs.gaps_offered > 0
    assert cs.gaps_offered == cs.gaps_accepted + cs.gaps_rejected
    assert cs.gaps_infeasible <= cs.gaps_rejected
    assert len(cs.pedestrian_wait_times_s) > 0
    assert len(cs.pedestrian_crossing_times_s) > 0
    assert all(w >= 0.0 for w in cs.pedestrian_wait_times_s)
    assert all(c > 0.0 for c in cs.pedestrian_crossing_times_s)
    assert all(pet >= 0.0 for pet in cs.pet_proxies_s)
    assert all(ttc >= 0.0 for ttc in cs.ttc_proxies_s)


def test_disabling_unsignalized_crossings_forces_signalized_only():
    cfg = load_config().with_overrides(
        {
            "simulation": {"total_duration_s": 180.0, "transient_window_s": 0.0},
            "gap_acceptance": {"enable_unsignalized_crossings": False},
        }
    )
    result = run_simulation(cfg, seed=101)
    cs = result.crossing_stats
    assert cs.unsignalized_crossings == 0
    assert cs.gaps_offered == 0
    assert cs.signalized_crossings > 0
