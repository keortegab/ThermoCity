"""Unit tests for logit destination/route choice, inclusive cost normalization, and finite M/M/1/K queues."""

import numpy as np

from thermocity.agents.pedestrian import Pedestrian
from thermocity.behavior import (
    evaluate_destination_choice,
    normalized_inclusive_cost,
    route_choice_probabilities,
)
from thermocity.commerce import EstablishmentState, build_establishments, handle_store_arrival
from thermocity.config import derive_rng_streams, load_config
from thermocity.geometry import build_intersection_geometry
from thermocity.simulation.events import EventLog


def test_inclusive_cost_normalization_prevents_route_duplication_bias():
    beta = 0.05
    c_single = normalized_inclusive_cost([50.0, 70.0], beta)
    c_duplicated = normalized_inclusive_cost([50.0, 50.0, 70.0, 70.0], beta)
    assert np.isclose(c_single, c_duplicated, atol=1e-12)

    # Continuous limit beta = 0
    assert np.isclose(normalized_inclusive_cost([40.0, 80.0], beta=0.0), 60.0)
    probs_zero = route_choice_probabilities([40.0, 80.0], beta=0.0)
    assert np.allclose(probs_zero, [0.5, 0.5])


def test_destination_choice_probabilities_monotonicity_and_bounds():
    cfg = load_config()
    geom = build_intersection_geometry(cfg.geometry)
    ests = build_establishments(cfg.commerce)

    ev_base = evaluate_destination_choice("NW", 1.3, 1.0, ests, geom, cfg)
    probs = list(ev_base.destination_probs.values())
    assert len(probs) == 4
    assert all(0.0 <= p <= 1.0 for p in probs)
    assert np.isclose(sum(probs), 1.0)
    # Closest store NW (0 crossings) must have highest probability from portal_NW
    assert ev_base.destination_probs["NW"] > ev_base.destination_probs["SE"]

    # Increasing w_SE must not reduce P(SE | NW)
    ests["SE"].w = 3.0
    ev_bigger = evaluate_destination_choice("NW", 1.3, 1.0, ests, geom, cfg)
    assert ev_bigger.destination_probs["SE"] > ev_base.destination_probs["SE"]

    # Extreme beta = 0 and equal sizes -> symmetric 0.25 each
    ests_sym = build_establishments(cfg.commerce)
    cfg_zero_beta = cfg.with_overrides({"choice": {"cost_sensitivity_beta_inv_s": 0.0}})
    ev_sym = evaluate_destination_choice("NW", 1.3, 1.0, ests_sym, geom, cfg_zero_beta)
    assert all(np.isclose(p, 0.25) for p in ev_sym.destination_probs.values())


def test_queue_capacity_service_scaling_and_lost_demand():
    cfg = load_config().with_overrides(
        {"commerce": {"base_queue_capacity": 3, "base_service_rate_hz": 0.2}}
    )
    ests = build_establishments(cfg.commerce)
    est = ests["NW"]
    assert est.capacity_k == 3
    assert np.isclose(est.service_rate_mu, 0.2)

    est.w = 1.5
    assert est.capacity_k == 5  # ceil(3 * 1.5) = 5
    assert np.isclose(est.service_rate_mu, 0.3)

    # Reset to capacity 2 to test saturation and lost demand
    est.w = 1.0
    est.base_queue_capacity = 2
    streams = derive_rng_streams(77)
    log = EventLog()
    exited_ids = []

    for i in range(4):
        ped = Pedestrian(
            agent_id=i + 1,
            portal_id="NW",
            position=np.array([-5.25, 5.25]),
            velocity=np.zeros(2),
            desired_speed=1.3,
            gap_margin_h=1.0,
            radius=0.3,
        )
        handle_store_arrival(ped, est, time_s=1.0 + i, rng_service=streams.commerce_service, event_log=log, on_exit=lambda p: exited_ids.append(p.agent_id))

    assert est.physical_arrivals == 4
    assert est.queue_entries == 2
    assert est.lost_demand == 2
    assert est.purchases_completed == 0  # Only completion increments purchases
    assert est.occupancy == 2
    assert len(exited_ids) == 2
