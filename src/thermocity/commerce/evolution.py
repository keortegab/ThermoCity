"""Slow multiplicative commercial size evolution and irreversible closure dynamics."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Dict, List

from thermocity.commerce.accounting import EconomicBlockRecord, compute_block_accounting
from thermocity.commerce.establishment import EstablishmentState
from thermocity.config import CommerceConfig

if TYPE_CHECKING:
    from thermocity.simulation.events import EventLog


def step_economic_block(
    establishments: Dict[str, EstablishmentState],
    block_idx: int,
    time_s: float,
    block_dt_s: float,
    cfg: CommerceConfig,
    event_log: EventLog,
) -> List[EconomicBlockRecord]:
    """Evaluate block economics and apply positive exponential size update for all stores.

    Formulation (MATHEMATICAL_MODEL.md Sec. 11):
        w_j^{k+1} = w_j^k * exp(epsilon * Delta_T_e * P_j^k / P_ref)
    Closed stores (w_j <= w_close) retain their last size and do not evolve further.
    """
    records: List[EconomicBlockRecord] = []
    eps_dt = cfg.adaptation_rate_epsilon_inv_s * block_dt_s
    p_ref = cfg.ref_profit_per_s

    for est_id, est in establishments.items():
        acct = compute_block_accounting(est, block_dt_s)
        w_before = est.w
        closed_now = False

        if est.is_open:
            exponent = eps_dt * (acct["net_profit_rate"] / p_ref)
            # Guard against numerical overflow under extreme test parameters while keeping w > 0
            exponent = max(-20.0, min(20.0, exponent))
            w_after = w_before * math.exp(exponent)
            est.w = w_after

            if w_after <= est.close_threshold_w:
                est.is_open = False
                closed_now = True
                event_log.record(
                    time_s,
                    "establishment_closed",
                    agent_id=None,
                    agent_type="establishment",
                    establishment_id=est_id,
                    w_before=w_before,
                    w_after=w_after,
                    close_threshold_w=est.close_threshold_w,
                )
        else:
            w_after = w_before

        rec = EconomicBlockRecord(
            block_idx=block_idx,
            time_s=round(time_s, 6),
            establishment_id=est_id,
            is_open=est.is_open,
            w_before=w_before,
            w_after=w_after,
            physical_area_m2=est.physical_area_m2,
            capacity_k=est.capacity_k,
            service_rate_mu_hz=est.service_rate_mu,
            choices_in_block=est.block_choices,
            arrivals_in_block=est.block_arrivals,
            queue_entries_in_block=est.block_queue_entries,
            purchases_in_block=est.block_purchases_completed,
            lost_demand_in_block=est.block_lost_demand,
            purchase_rate_q_hz=acct["purchase_rate_q_hz"],
            productivity_pi=acct["productivity_pi"],
            revenue_rate=acct["revenue_rate"],
            fixed_cost_rate=acct["fixed_cost_rate"],
            variable_cost_rate=acct["variable_cost_rate"],
            operating_cost_rate=acct["operating_cost_rate"],
            net_profit_rate=acct["net_profit_rate"],
            closed_in_block=closed_now,
        )
        records.append(rec)

        event_log.record(
            time_s,
            "economic_block_updated",
            agent_id=None,
            agent_type="establishment",
            establishment_id=est_id,
            block_idx=block_idx,
            w_before=w_before,
            w_after=w_after,
            purchases=est.block_purchases_completed,
            net_profit_rate=acct["net_profit_rate"],
            productivity_pi=acct["productivity_pi"],
            is_open=est.is_open,
        )

        est.reset_block_counters()

    return records
