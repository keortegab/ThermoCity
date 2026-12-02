"""Commercial observable time-series extraction and summary helpers."""

from __future__ import annotations

from typing import Dict

import pandas as pd

from thermocity.analysis.symmetry import compute_distribution_metrics
from thermocity.commerce.establishment import EstablishmentState


def summarize_establishments(establishments: Dict[str, EstablishmentState]) -> Dict[str, Dict[str, float | int | bool]]:
    """Build summary dictionary distinguishing cumulative counts from instantaneous occupancy."""
    return {
        eid: {
            "is_open": est.is_open,
            "w": est.w,
            "physical_area_m2": est.physical_area_m2,
            "capacity_k": est.capacity_k,
            "service_rate_mu_hz": est.service_rate_mu,
            "current_occupancy": est.current_occupancy,
            "current_waiting": est.current_waiting_count,
            "cumulative_choices": est.destinations_chosen,
            "cumulative_arrivals": est.physical_arrivals,
            "cumulative_queue_entries": est.queue_entries,
            "cumulative_purchases": est.purchases_completed,
            "cumulative_lost_demand": est.lost_demand,
        }
        for eid, est in establishments.items()
    }


def compute_cumulative_distribution(establishments: Dict[str, EstablishmentState]):
    """Compute S_norm, H, and m from cumulative purchases completed."""
    counts = {eid: float(est.purchases_completed) for eid, est in establishments.items()}
    return compute_distribution_metrics(counts)


def economic_history_to_dataframe(economic_history) -> pd.DataFrame:
    """Convert EconomicBlockRecord sequence into a tidy pandas DataFrame."""
    if not economic_history:
        return pd.DataFrame()
    return pd.DataFrame([rec.__dict__ for rec in economic_history])
