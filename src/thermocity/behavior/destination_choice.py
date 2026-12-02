"""Random-utility logit destination choice among operational establishments."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Tuple

import numpy as np

from thermocity.behavior.route_choice import (
    RouteOption,
    build_route_options,
    normalized_inclusive_cost,
    route_choice_probabilities,
)
from thermocity.commerce.establishment import EstablishmentState
from thermocity.config import QUADRANTS, ThermoCityConfig
from thermocity.geometry.intersection import IntersectionGeometry


@dataclass(frozen=True)
class DestinationEvaluation:
    """Computed inclusive costs, destination probabilities, and candidate routes."""

    eligible_ids: List[str]
    inclusive_costs_s: Dict[str, float]
    destination_probs: Dict[str, float]
    route_options_by_dest: Dict[str, List[RouteOption]]


def evaluate_destination_choice(
    portal_id: str,
    ped_v0: float,
    ped_h: float,
    establishments: Dict[str, EstablishmentState],
    geometry: IntersectionGeometry,
    config: ThermoCityConfig,
) -> DestinationEvaluation:
    """Evaluate destination probabilities P(j | i) over open, non-full establishments."""
    beta = config.choice.cost_sensitivity_beta_inv_s
    a_exp = config.choice.attractiveness_exponent_a

    eligible: List[str] = []
    inclusive_costs: Dict[str, float] = {}
    routes_by_dest: Dict[str, List[RouteOption]] = {}
    log_weights: List[float] = []

    for est_id in QUADRANTS:
        est = establishments[est_id]
        if not est.is_open or est.is_full or est.w <= 0.0:
            continue
        q_wait = est.expected_queue_wait_s
        options = build_route_options(
            portal_id=portal_id,
            establishment_id=est_id,
            ped_v0=ped_v0,
            ped_h=ped_h,
            expected_queue_wait_s=q_wait,
            geometry=geometry,
            config=config,
        )
        if not options:
            continue
        c_star = normalized_inclusive_cost([opt.total_cost_s for opt in options], beta)
        eligible.append(est_id)
        inclusive_costs[est_id] = c_star
        routes_by_dest[est_id] = options
        log_weights.append(a_exp * math.log(est.w) - beta * c_star)

    if not eligible:
        return DestinationEvaluation(
            eligible_ids=[],
            inclusive_costs_s={},
            destination_probs={},
            route_options_by_dest={},
        )

    lw_arr = np.asarray(log_weights, dtype=float)
    lw_shifted = lw_arr - float(np.max(lw_arr))
    probs_arr = np.exp(lw_shifted)
    probs_arr = probs_arr / float(np.sum(probs_arr))

    dest_probs = {est_id: float(p) for est_id, p in zip(eligible, probs_arr)}
    return DestinationEvaluation(
        eligible_ids=eligible,
        inclusive_costs_s=inclusive_costs,
        destination_probs=dest_probs,
        route_options_by_dest=routes_by_dest,
    )


def choose_destination_and_route(
    portal_id: str,
    ped_v0: float,
    ped_h: float,
    establishments: Dict[str, EstablishmentState],
    geometry: IntersectionGeometry,
    config: ThermoCityConfig,
    rng: np.random.Generator,
) -> Tuple[str | None, RouteOption | None, DestinationEvaluation]:
    """Sample destination j ~ P(j | i) and conditional route r ~ P(r | i, j)."""
    evaluation = evaluate_destination_choice(
        portal_id=portal_id,
        ped_v0=ped_v0,
        ped_h=ped_h,
        establishments=establishments,
        geometry=geometry,
        config=config,
    )
    if not evaluation.eligible_ids:
        return None, None, evaluation

    dest_probs = np.array([evaluation.destination_probs[eid] for eid in evaluation.eligible_ids], dtype=float)
    dest_idx = int(rng.choice(len(evaluation.eligible_ids), p=dest_probs))
    chosen_dest = evaluation.eligible_ids[dest_idx]

    route_opts = evaluation.route_options_by_dest[chosen_dest]
    r_probs = route_choice_probabilities(
        [opt.total_cost_s for opt in route_opts],
        config.choice.cost_sensitivity_beta_inv_s,
    )
    route_idx = int(rng.choice(len(route_opts), p=r_probs))
    return chosen_dest, route_opts[route_idx], evaluation
