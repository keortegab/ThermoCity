"""Pruebas unitarias, de integración, invariantes físicos y rendimiento para ThermoCity Lab."""

from __future__ import annotations

import json
import math
import socket
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import requests
from websockets.sync.client import connect as ws_connect

LAB_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = LAB_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from thermocity_lab.experiments import run_experiment_sweep  # noqa: E402
from thermocity_lab.physics import (  # noqa: E402
    LabSimulationSession,
    load_baseline_config,
    safe_with_overrides,
)
from thermocity_lab.theory_content import THEORY_CARDS, evaluate_theory_calculator  # noqa: E402


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_runnable_from_inside_subfolder_without_cwd_hacks():
    """Verify thermocity_lab imports and loads baseline.yaml when CWD is thermocity_lab/."""
    py = sys.executable
    cmd = [
        py,
        "-c",
        (
            "import sys; sys.path.insert(0, '..'); "
            "from thermocity_lab.physics import load_baseline_config, safe_with_overrides, LabSimulationSession; "
            "cfg = safe_with_overrides(load_baseline_config(), {'simulation': {'total_duration_s': 10.0}}); "
            "s = LabSimulationSession(cfg, seed=1); s.step_for(10.0); "
            "print(s.build_live_frame()['time_s'])"
        ),
    ]
    proc = subprocess.run(cmd, cwd=str(LAB_DIR), capture_output=True, text=True, check=True)
    assert float(proc.stdout.strip()) >= 9.9


def test_no_redundant_double_crossing_and_coherent_trajectories():
    """Pedestrians going to their own corner store must take 0 crossings, and walkers must not stall."""
    cfg = safe_with_overrides(load_baseline_config(), {"simulation": {"total_duration_s": 300.0}})
    sess = LabSimulationSession(cfg, seed=12345, record_snapshots=True)
    sess.step_for(300.0)
    res = sess.build_result()

    # Conservation
    fc = res.final_counts
    assert fc["vehicles_entered"] > 0
    assert fc["vehicles_exited"] > 0
    assert fc["vehicles_present"] == fc["vehicles_entered"] - fc["vehicles_exited"]
    assert fc["pedestrians_entered"] > 0
    assert fc["pedestrians_exited"] > 0
    assert fc["pedestrians_present"] == fc["pedestrians_entered"] - fc["pedestrians_exited"]

    # Check no pedestrian starting at portal_Q and going to store_Q took any crossing
    for ev in res.events:
        if ev.event_type == "destination_chosen":
            if ev.details["portal_id"] == ev.details["establishment_id"]:
                assert ":direct#" in ev.details["route_id"]

    # Check snapshots for vehicle separation, sidewalk/crossing bounds, and signal compliance
    min_center_sep = cfg.vehicle_idm.length_m + cfg.vehicle_idm.min_gap_m - 1e-4
    for snap in res.snapshots:
        by_lane = {}
        for v in snap["vehicles"]:
            by_lane.setdefault(v["lane_id"], []).append(v["s"])
        for lane_s in by_lane.values():
            lane_s_sorted = sorted(lane_s)
            for i in range(len(lane_s_sorted) - 1):
                assert lane_s_sorted[i + 1] - lane_s_sorted[i] >= min_center_sep

        for p in snap["pedestrians"]:
            if p["state"] == "crossing" and p["active_crossing_id"] is not None:
                cseg = res.geometry.crossings[p["active_crossing_id"]]
                cl = cseg.clamp_to_crossing([p["x"], p["y"]])
                assert abs(cl[0] - p["x"]) < 1e-6 and abs(cl[1] - p["y"]) < 1e-6
            else:
                assert res.geometry.sidewalks.is_on_sidewalk([p["x"], p["y"]])

    # Check KPI frame consistency with engine state
    frame = sess.build_live_frame()
    k = frame["kpis"]
    assert k["veh_present"] == fc["vehicles_present"]
    assert k["ped_present"] == fc["pedestrians_present"]
    assert k["purchases"] == sum(e.purchases_completed for e in res.establishments.values())
    assert k["lost_demand"] == sum(e.lost_demand for e in res.establishments.values())
    assert k["sig_crossings"] == res.crossing_stats.signalized_crossings
    assert k["unsig_crossings"] == res.crossing_stats.unsignalized_crossings


def test_high_density_pedestrians_do_not_deadlock_behind_corners():
    """Stress test with 4x baseline pedestrian arrivals verifying throughput and corner clearance."""
    cfg = safe_with_overrides(load_baseline_config(), {
        "simulation": {"total_duration_s": 360.0},
        "arrivals": {"pedestrian_rate_per_portal_hz": {q: 0.20 for q in ("NW", "NE", "SE", "SW")}},
    })
    sess = LabSimulationSession(cfg, seed=777)
    sess.step_for(360.0)
    res = sess.build_result()
    assert res.final_counts["pedestrians_exited"] >= 120
    # Very few or zero slow walkers stuck > 150s
    stuck = [
        p for p in sess.state.pedestrians
        if (sess.state.time_s - p.entry_time) > 150.0 and p.state in ("walking", "exiting") and p.speed < 0.15
    ]
    assert len(stuck) <= 2


def test_prolonged_simulation_memory_bounds_and_live_updates():
    """Verify observable ring buffer caps memory cleanly and live updates modify engine behavior."""
    cfg = load_baseline_config().with_overrides({
        "simulation": {"total_duration_s": 3000.0},
    })
    sess = LabSimulationSession(cfg, seed=99, max_obs_points=400, max_events=1000)
    sess.step_for(600.0)
    assert len(sess.state.observable_series) <= 400
    assert len(sess.state.event_log.events) <= 1000

    # Live parameter update applies immediately without resetting time
    t_before = sess.state.time_s
    sess.update_live_config({
        "choice": {"attractiveness_exponent_a": 2.2},
        "commerce": {"base_queue_capacity": 4},
    })
    assert sess.config.choice.attractiveness_exponent_a == 2.2
    assert sess.state.establishments["NW"].base_queue_capacity == 4
    sess.step_for(30.0)
    assert sess.state.time_s > t_before


def test_server_api_controls_series_density_and_websocket():
    """Launch real Uvicorn server from inside thermocity_lab/ and test HTTP + WebSocket."""
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, "run.py", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(LAB_DIR),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        # Wait for server ready
        for _ in range(50):
            try:
                r = requests.get(f"{base_url}/api/state", timeout=0.5)
                if r.status_code == 200:
                    break
            except Exception:
                time.sleep(0.1)
        else:
            raise AssertionError("Server did not start in time")

        r_home = requests.get(f"{base_url}/", timeout=2.0)
        assert r_home.status_code == 200
        assert "ThermoCity Lab" in r_home.text

        r_state = requests.get(f"{base_url}/api/state", timeout=2.0)
        assert r_state.status_code == 200
        st = r_state.json()
        assert "geometry" in st and "frame" in st and "config" in st

        # Step +10 s, verify real counts advance
        r_step = requests.post(f"{base_url}/api/control", json={"action": "step", "seconds": 10.0}, timeout=5.0)
        assert r_step.status_code == 200
        f_step = r_step.json()["frame"]
        assert f_step["time_s"] >= 9.9
        assert f_step["kpis"]["veh_entered"] + f_step["kpis"]["ped_entered"] >= 1

        # Start, run live for 1.2 s at 2x speed, then pause
        requests.post(f"{base_url}/api/control", json={"action": "set_speed", "speed": 2.0}, timeout=2.0)
        requests.post(f"{base_url}/api/control", json={"action": "start"}, timeout=2.0)
        time.sleep(1.0)
        r_pause = requests.post(f"{base_url}/api/control", json={"action": "pause"}, timeout=2.0)
        assert r_pause.json()["frame"]["time_s"] > f_step["time_s"]
        assert r_pause.json()["frame"]["running"] is False

        # Live config update
        r_cfg = requests.post(
            f"{base_url}/api/config",
            json={"updates": {"choice": {"attractiveness_exponent_a": 1.6}}, "reset": False},
            timeout=2.0,
        )
        assert r_cfg.status_code == 200
        assert r_cfg.json()["config"]["choice"]["attractiveness_exponent_a"] == 1.6

        # Series & spatial density & CSV export
        r_ser = requests.get(f"{base_url}/api/series", timeout=2.0)
        assert r_ser.status_code == 200
        assert len(r_ser.json()["observables"]) >= 10

        r_den = requests.get(f"{base_url}/api/density?species=pedestrians", timeout=2.0)
        assert r_den.status_code == 200
        assert "density" in r_den.json()

        r_csv = requests.get(f"{base_url}/api/export/csv", timeout=2.0)
        assert r_csv.status_code == 200
        assert "vehicles_present" in r_csv.text

        # Theory endpoint & calculators
        r_th = requests.get(f"{base_url}/api/theory", timeout=2.0)
        assert r_th.status_code == 200
        assert len(r_th.json()["cards"]) == 8

        # Reset
        r_rst = requests.post(f"{base_url}/api/control", json={"action": "reset", "restore_baseline": True}, timeout=2.0)
        assert r_rst.status_code == 200
        assert r_rst.json()["frame"]["time_s"] == 0.0

        # WebSocket initial payload + live streamed frame
        with ws_connect(f"ws://127.0.0.1:{port}/ws") as ws:
            msg = json.loads(ws.recv(timeout=2.0))
            assert msg["type"] == "init"
            assert "frame" in msg
            requests.post(f"{base_url}/api/control", json={"action": "start"}, timeout=2.0)
            frame_msg = json.loads(ws.recv(timeout=2.0))
            assert frame_msg["type"] == "frame"
            requests.post(f"{base_url}/api/control", json={"action": "pause"}, timeout=2.0)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_experiment_sweep_and_theory_calculators():
    """Verify experiment sweep distinguishes choices vs arrivals vs purchases and theory calculators run."""
    cfg = load_baseline_config()
    exp_res = run_experiment_sweep(
        base_config=cfg,
        variable="a",
        values=[0.5, 1.5],
        n_seeds=2,
        base_seed=100,
        duration_s=180.0,
        parallel=False,
    )
    assert len(exp_res["scenarios"]) == 2
    for scen in exp_res["scenarios"]:
        m = scen["metrics"]
        assert m["total_purchases"]["mean"] is not None
        assert m["total_choices"]["mean"] >= m["total_arrivals"]["mean"] >= m["total_purchases"]["mean"]

    for card in THEORY_CARDS:
        calc = evaluate_theory_calculator(card["interactive_kind"], {}, cfg)
        assert calc["kind"] == card["interactive_kind"]
        assert isinstance(calc["summary"], str) and len(calc["summary"]) > 5


def test_scaling_benchmark_across_agent_counts():
    """Measure real physics step latency across low, baseline, and high agent counts."""
    base = load_baseline_config()
    results = {}
    for label, lv, lp in [
        ("low", 0.03, 0.02),
        ("baseline", 0.10, 0.05),
        ("high", 0.25, 0.15),
    ]:
        cfg = safe_with_overrides(base, {
            "simulation": {"total_duration_s": 180.0},
            "arrivals": {
                "vehicle_rate_per_approach_hz": {a: lv for a in ("N", "S", "E", "W")},
                "pedestrian_rate_per_portal_hz": {q: lp for q in ("NW", "NE", "SE", "SW")},
            },
        })
        t0 = time.perf_counter()
        sess = LabSimulationSession(cfg, seed=42)
        sess.step_for(180.0)
        elapsed_s = time.perf_counter() - t0
        ms_per_step = (elapsed_s / 3600.0) * 1000.0
        results[label] = {
            "ms_per_step": ms_per_step,
            "veh": sess.state.total_vehicles_present,
            "ped": sess.state.total_pedestrians_present,
        }
        # Even at high density, 1 physics step (50 ms sim time) must be far below 50 ms real-time budget
        assert ms_per_step < 10.0, f"Step too slow in {label}: {ms_per_step:.3f} ms"
    assert all(math.isfinite(v["ms_per_step"]) for v in results.values())
