"""Integration tests for Milestone 4: end-to-end urban choice, crossings, queues, and purchases."""

from thermocity.config import load_config
from thermocity.simulation import run_simulation


def test_end_to_end_commercial_lifecycle_and_queue_accounting():
    cfg = load_config().with_overrides(
        {
            "simulation": {"total_duration_s": 600.0, "transient_window_s": 0.0},
            "arrivals": {
                "pedestrian_rate_per_portal_hz": {"NW": 0.08, "NE": 0.08, "SE": 0.08, "SW": 0.08},
            },
        }
    )
    result = run_simulation(cfg, seed=4242)

    fc = result.final_counts
    assert fc["pedestrians_entered"] > 0
    assert fc["pedestrians_exited"] > 0
    assert fc["pedestrians_present"] == fc["pedestrians_entered"] - fc["pedestrians_exited"]

    total_chosen = sum(est.destinations_chosen for est in result.establishments.values())
    total_arrived = sum(est.physical_arrivals for est in result.establishments.values())
    total_queued = sum(est.queue_entries for est in result.establishments.values())
    total_purchased = sum(est.purchases_completed for est in result.establishments.values())
    total_lost = sum(est.lost_demand for est in result.establishments.values())

    assert total_chosen + result.no_open_alternative_exits == fc["pedestrians_entered"]
    assert total_arrived > 0
    assert total_purchased > 0

    for eid, est in result.establishments.items():
        assert est.physical_arrivals <= est.destinations_chosen
        assert est.queue_entries + est.lost_demand == est.physical_arrivals
        assert est.purchases_completed + est.occupancy == est.queue_entries
        assert est.occupancy <= est.capacity_k

    # Check snapshot queue capacity invariants
    for snap in result.snapshots:
        for eid, erec in snap["establishments"].items():
            assert erec["current_occupancy"] <= erec["capacity_k"]


def test_queue_saturation_produces_lost_demand():
    cfg = load_config().with_overrides(
        {
            "simulation": {"total_duration_s": 360.0, "transient_window_s": 0.0},
            "arrivals": {
                "pedestrian_rate_per_portal_hz": {"NW": 0.25, "NE": 0.25, "SE": 0.25, "SW": 0.25},
            },
            "commerce": {
                "base_queue_capacity": 2,
                "base_service_rate_hz": 0.03,
            },
        }
    )
    result = run_simulation(cfg, seed=888)
    total_lost = sum(e.lost_demand for e in result.establishments.values())
    total_arrived = sum(e.physical_arrivals for e in result.establishments.values())
    total_purchased = sum(e.purchases_completed for e in result.establishments.values())

    assert total_arrived > 0
    assert total_lost > 0 or result.no_open_alternative_exits > 0
    assert total_purchased < total_arrived


def test_attractiveness_asymmetry_shifts_choices_and_purchases():
    cfg = load_config().with_overrides(
        {
            "simulation": {"total_duration_s": 420.0, "transient_window_s": 0.0},
            "arrivals": {
                "pedestrian_rate_per_portal_hz": {"NW": 0.08, "NE": 0.08, "SE": 0.08, "SW": 0.08},
            },
            "choice": {"attractiveness_exponent_a": 1.8},
            "commerce": {
                "initial_size_w": {"NW": 3.0, "NE": 1.0, "SE": 1.0, "SW": 1.0},
            },
        }
    )
    result = run_simulation(cfg, seed=777)
    nw = result.establishments["NW"]
    others = [result.establishments[k] for k in ("NE", "SE", "SW")]
    assert nw.destinations_chosen > max(o.destinations_chosen for o in others)
    assert nw.purchases_completed > max(o.purchases_completed for o in others)
