"""Contrast between reduced-model analytical predictions and full spatial ThermoCity runs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict

import numpy as np
import pandas as pd

from thermocity.analysis.symmetry import compute_distribution_metrics
from thermocity.config import QUADRANTS, ThermoCityConfig
from thermocity.observables.commerce import economic_history_to_dataframe
from thermocity.simulation.engine import SimulationResult
from thermocity.theory.reduced_economy import (
    ReducedEconomyParams,
    ReducedTrajectoryResult,
    SymmetricStabilityResult,
    analyze_symmetric_stability,
    solve_reduced_profit_ode,
)


@dataclass(frozen=True)
class TheorySimulationContrast:
    """Quantitative comparison between reduced theoretical trajectory and full spatial simulation."""

    effective_lambda_hz: float
    lambda_source_label: str
    stability: SymmetricStabilityResult
    reduced_trajectory: ReducedTrajectoryResult
    sim_times_s: np.ndarray
    sim_w_series: np.ndarray  # shape (T, 4)
    sim_purchases_rate_hz: np.ndarray  # shape (T, 4)
    sim_profit_series: np.ndarray  # shape (T, 4)
    sim_productivity_series: np.ndarray  # shape (T, 4)
    sim_entropy_series: np.ndarray
    sim_symmetry_m_series: np.ndarray
    w_rmse: float
    final_w_abs_diff: Dict[str, float]
    final_share_abs_diff: Dict[str, float]


def extract_reduced_params_from_config(
    config: ThermoCityConfig,
    effective_lambda_hz: float,
) -> ReducedEconomyParams:
    """Build symmetric ReducedEconomyParams using project baseline/scenario parameters (NW as reference)."""
    ref = "NW"
    return ReducedEconomyParams(
        total_demand_rate_lambda_hz=effective_lambda_hz,
        attractiveness_exponent_a=config.choice.attractiveness_exponent_a,
        revenue_per_purchase_p=config.commerce.revenue_per_purchase[ref],
        fixed_cost_c0=config.commerce.fixed_cost_per_s[ref],
        proportional_cost_c1=config.commerce.proportional_cost_per_s[ref],
        ref_profit_p_ref=config.commerce.ref_profit_per_s,
        adaptation_rate_epsilon_inv_s=config.commerce.adaptation_rate_epsilon_inv_s,
        w_ref_m2=config.commerce.w_ref_m2,
    )


def contrast_reduced_theory_with_run(
    config: ThermoCityConfig,
    econ_df: pd.DataFrame,
    lambda_mode: str = "observed_completed",
) -> TheorySimulationContrast:
    """Compare reduced-model ODE predictions against a completed simulation's block economics."""
    if econ_df.empty:
        raise ValueError("econ_df must contain at least one completed economic block")

    times = np.sort(econ_df["time_s"].unique().astype(float))
    n_t = len(times)
    sim_w = np.zeros((n_t, 4), dtype=float)
    sim_q = np.zeros((n_t, 4), dtype=float)
    sim_prof = np.zeros((n_t, 4), dtype=float)
    sim_pi = np.zeros((n_t, 4), dtype=float)
    sim_s = np.zeros(n_t, dtype=float)
    sim_m = np.zeros(n_t, dtype=float)

    for idx, t_val in enumerate(times):
        sub = econ_df[econ_df["time_s"] == t_val].set_index("establishment_id")
        q_row = {}
        for j, eid in enumerate(QUADRANTS):
            sim_w[idx, j] = float(sub.loc[eid, "w_after"])
            sim_q[idx, j] = float(sub.loc[eid, "purchase_rate_q_hz"])
            sim_prof[idx, j] = float(sub.loc[eid, "net_profit_rate"])
            sim_pi[idx, j] = float(sub.loc[eid, "productivity_pi"])
            q_row[eid] = sim_q[idx, j]
        dist = compute_distribution_metrics(q_row)
        sim_s[idx] = float("nan") if dist.normalized_entropy is None else dist.normalized_entropy
        sim_m[idx] = float("nan") if dist.symmetry_order_m is None else dist.symmetry_order_m

    if lambda_mode == "portal_potential":
        eff_lam = float(sum(config.arrivals.pedestrian_rate_per_portal_hz.values()))
        lam_label = "Tasa potencial total de llegada en portales Σλ_p"
    else:
        eff_lam = float(np.mean(np.sum(sim_q, axis=1)))
        lam_label = "Tasa media observada de compras completadas ΣQ_j"

    params = extract_reduced_params_from_config(config, effective_lambda_hz=eff_lam)
    stability = analyze_symmetric_stability(params)

    w0 = np.array([config.commerce.initial_size_w[q] for q in QUADRANTS], dtype=float)
    reduced_traj = solve_reduced_profit_ode(
        w0=w0,
        params=params,
        t_span=(0.0, float(times[-1])),
        t_eval=times,
    )

    w_rmse = float(np.sqrt(np.mean((sim_w - reduced_traj.w_series) ** 2)))
    final_w_diff = {
        q: float(sim_w[-1, j] - reduced_traj.w_series[-1, j])
        for j, q in enumerate(QUADRANTS)
    }

    sim_total_q = float(np.sum(sim_q[-1]))
    final_share_diff = {}
    for j, q in enumerate(QUADRANTS):
        sim_sh = (sim_q[-1, j] / sim_total_q) if sim_total_q > 0.0 else float("nan")
        red_sh = float(reduced_traj.shares_series[-1, j])
        final_share_diff[q] = float(sim_sh - red_sh)

    return TheorySimulationContrast(
        effective_lambda_hz=eff_lam,
        lambda_source_label=lam_label,
        stability=stability,
        reduced_trajectory=reduced_traj,
        sim_times_s=times,
        sim_w_series=sim_w,
        sim_purchases_rate_hz=sim_q,
        sim_profit_series=sim_prof,
        sim_productivity_series=sim_pi,
        sim_entropy_series=sim_s,
        sim_symmetry_m_series=sim_m,
        w_rmse=w_rmse,
        final_w_abs_diff=final_w_diff,
        final_share_abs_diff=final_share_diff,
    )


def contrast_from_simulation_result(
    result: SimulationResult,
    lambda_mode: str = "observed_completed",
) -> TheorySimulationContrast:
    """Convenience wrapper accepting an in-memory SimulationResult."""
    econ_df = economic_history_to_dataframe(result.economic_history)
    return contrast_reduced_theory_with_run(result.config, econ_df, lambda_mode=lambda_mode)
