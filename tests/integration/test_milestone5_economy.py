"""Integration tests for Milestone 5: coupled economic evolution, closure, and reproducibility."""

from thermocity.config import load_config
from thermocity.simulation import run_simulation


def test_economic_updates_only_at_block_boundaries_and_scale_capacity():
    cfg = load_config().with_overrides(
        {
            "simulation": {
                "total_duration_s": 180.0,
                "transient_window_s": 0.0,
                "economic_block_dt_s": 60.0,
                "snapshot_dt_s": 10.0,
            },
            "arrivals": {
                "pedestrian_rate_per_portal_hz": {"NW": 0.12, "NE": 0.12, "SE": 0.12, "SW": 0.12},
            },
            "commerce": {
                "adaptation_rate_epsilon_inv_s": 0.005,  # Accelerated slightly to see measurable w growth in 180s
                "revenue_per_purchase": {"NW": 2.0, "NE": 2.0, "SE": 2.0, "SW": 2.0},
            },
        }
    )
    res = run_simulation(cfg, seed=1010)

    # 3 blocks x 4 stores = 12 economic records
    assert len(res.economic_history) == 12
    assert res.economic_history[0].time_s == 60.0

    # Check w remained exactly at initial 1.0 during all snapshots before t=60.0
    for snap in res.snapshots:
        if snap["time_s"] < 60.0:
            for erec in snap["establishments"].values():
                assert erec["w"] == 1.0

    # Positive profit should grow w > 1.0 and increase capacity_k >= 9
    assert any(est.w > 1.0 for est in res.establishments.values())
    for est in res.establishments.values():
        assert est.w > 0.0
        if est.w > 1.0:
            assert est.capacity_k >= 9
            assert est.service_rate_mu > cfg.commerce.base_service_rate_hz


def test_store_closure_stops_subsequent_destination_choices():
    # Make NW unprofitable and near closure so it closes early, while NE/SE/SW stay healthy
    cfg = load_config().with_overrides(
        {
            "simulation": {
                "total_duration_s": 300.0,
                "transient_window_s": 0.0,
                "economic_block_dt_s": 60.0,
            },
            "arrivals": {
                "pedestrian_rate_per_portal_hz": {"NW": 0.06, "NE": 0.06, "SE": 0.06, "SW": 0.06},
            },
            "commerce": {
                "initial_size_w": {"NW": 0.18, "NE": 1.0, "SE": 1.0, "SW": 1.0},
                "fixed_cost_per_s": {"NW": 0.25, "NE": 0.01, "SE": 0.01, "SW": 0.01},
                "adaptation_rate_epsilon_inv_s": 0.01,
                "close_threshold_w": 0.10,
            },
        }
    )
    res = run_simulation(cfg, seed=2025)
    nw = res.establishments["NW"]
    assert not nw.is_open
    assert nw.w > 0.0

    close_events = [
        ev for ev in res.events
        if ev.event_type == "establishment_closed" and ev.details["establishment_id"] == "NW"
    ]
    assert len(close_events) == 1
    close_t = close_events[0].time_s

    # No pedestrian arriving strictly after closure may choose NW
    choices_after_close = [
        ev for ev in res.events
        if ev.event_type == "destination_chosen"
        and ev.time_s > close_t + 1e-6
        and ev.details["establishment_id"] == "NW"
    ]
    assert len(choices_after_close) == 0
    assert all(res.establishments[k].is_open for k in ("NE", "SE", "SW"))


def test_all_stores_closing_triggers_no_open_alternative_exits():
    cfg = load_config().with_overrides(
        {
            "simulation": {
                "total_duration_s": 240.0,
                "transient_window_s": 0.0,
                "economic_block_dt_s": 60.0,
            },
            "arrivals": {
                "pedestrian_rate_per_portal_hz": {"NW": 0.05, "NE": 0.05, "SE": 0.05, "SW": 0.05},
            },
            "commerce": {
                "initial_size_w": {"NW": 0.2, "NE": 0.2, "SE": 0.2, "SW": 0.2},
                "fixed_cost_per_s": {"NW": 0.5, "NE": 0.5, "SE": 0.5, "SW": 0.5},
                "adaptation_rate_epsilon_inv_s": 0.02,
            },
        }
    )
    res = run_simulation(cfg, seed=99)
    assert all(not est.is_open for est in res.establishments.values())
    assert res.no_open_alternative_exits > 0


def test_economic_evolution_reproducible_for_same_seed():
    cfg = load_config().with_overrides(
        {
            "simulation": {"total_duration_s": 180.0, "transient_window_s": 0.0},
        }
    )
    r1 = run_simulation(cfg, seed=321)
    r2 = run_simulation(cfg, seed=321)
    assert r1.economic_history == r2.economic_history
    assert {k: v.w for k, v in r1.establishments.items()} == {k: v.w for k, v in r2.establishments.items()}
