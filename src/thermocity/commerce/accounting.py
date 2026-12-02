"""Dimensional economic accounting per establishment and temporal block."""

from __future__ import annotations

from dataclasses import dataclass

from thermocity.commerce.establishment import EstablishmentState


@dataclass(frozen=True)
class EconomicBlockRecord:
    """Economic and commercial observables for one establishment over one block Delta T_e."""

    block_idx: int
    time_s: float
    establishment_id: str
    is_open: bool
    w_before: float
    w_after: float
    physical_area_m2: float
    capacity_k: int
    service_rate_mu_hz: float
    choices_in_block: int
    arrivals_in_block: int
    queue_entries_in_block: int
    purchases_in_block: int
    lost_demand_in_block: int
    purchase_rate_q_hz: float  # Q_j [customers/s]
    productivity_pi: float  # Pi_j [customers / (s * m^2)]
    revenue_rate: float  # R_j [credits/s]
    fixed_cost_rate: float  # c_0,j [credits/s]
    variable_cost_rate: float  # c_1,j * w_j [credits/s]
    operating_cost_rate: float  # C_op,j [credits/s]
    net_profit_rate: float  # P_j [credits/s]
    closed_in_block: bool = False


def compute_block_accounting(
    est: EstablishmentState,
    block_dt_s: float,
) -> dict[str, float]:
    """Compute Q_j, productivity Pi_j, revenue R_j, operating cost C_op_j, and net profit P_j.

    Revenue is strictly computed from completed purchases (block_purchases_completed),
    never from choices or physical arrivals.
    """
    if block_dt_s <= 0.0:
        raise ValueError("block_dt_s must be positive")

    q_rate = est.block_purchases_completed / block_dt_s
    area_m2 = est.w * est.w_ref_m2
    productivity = q_rate / area_m2 if area_m2 > 0.0 else 0.0
    revenue = est.revenue_per_purchase * q_rate
    fixed_cost = est.fixed_cost_per_s
    variable_cost = est.proportional_cost_per_s * est.w
    operating_cost = fixed_cost + variable_cost
    net_profit = revenue - operating_cost

    return {
        "purchase_rate_q_hz": q_rate,
        "physical_area_m2": area_m2,
        "productivity_pi": productivity,
        "revenue_rate": revenue,
        "fixed_cost_rate": fixed_cost,
        "variable_cost_rate": variable_cost,
        "operating_cost_rate": operating_cost,
        "net_profit_rate": net_profit,
    }
