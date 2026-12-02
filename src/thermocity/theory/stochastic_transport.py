"""Analytical relations for open Poisson arrivals, IDM equilibrium, signals, and gap acceptance (Areas 1-3)."""

from __future__ import annotations

import math
from typing import Tuple

import numpy as np

from thermocity.config import GapAcceptanceConfig, IDMConfig, SignalsConfig


def poisson_pmf(k: np.ndarray, lam_dt: float) -> np.ndarray:
    """Exact Poisson probability mass P(N = k) = exp(-mu) * mu^k / k! for mu = lambda * dt."""
    k_arr = np.asarray(k, dtype=int)
    if lam_dt <= 0.0:
        return np.where(k_arr == 0, 1.0, 0.0)
    out = np.zeros_like(k_arr, dtype=float)
    for idx, kval in enumerate(k_arr):
        if kval >= 0:
            out[idx] = math.exp(-lam_dt + kval * math.log(lam_dt) - math.lgamma(kval + 1))
    return out


def exponential_interarrival_pdf(t: np.ndarray, rate_hz: float) -> np.ndarray:
    """Exact exponential inter-arrival density f(t) = lambda * exp(-lambda * t) for t >= 0."""
    t_arr = np.asarray(t, dtype=float)
    if rate_hz <= 0.0:
        return np.zeros_like(t_arr)
    return np.where(t_arr >= 0.0, rate_hz * np.exp(-rate_hz * t_arr), 0.0)


def idm_equilibrium_spacing(v: np.ndarray, cfg: IDMConfig) -> np.ndarray:
    """Steady-state bumper-to-bumper IDM spacing s_eq(v) [m] for dv=0, a=0."""
    v_arr = np.clip(np.asarray(v, dtype=float), 0.0, cfg.desired_speed_mean_mps * 0.9999)
    v0 = cfg.desired_speed_mean_mps
    denom = np.sqrt(np.maximum(1e-9, 1.0 - (v_arr / v0) ** cfg.delta))
    return (cfg.min_gap_m + v_arr * cfg.headway_time_s) / denom


def idm_fundamental_diagram(cfg: IDMConfig, n_points: int = 120) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Derive homogeneous IDM equilibrium (speed v, density k [veh/m], flow q [veh/s])."""
    v_grid = np.linspace(0.0, cfg.desired_speed_mean_mps * 0.995, n_points)
    s_eq = idm_equilibrium_spacing(v_grid, cfg)
    density = 1.0 / (cfg.length_m + s_eq)
    flow = v_grid * density
    return v_grid, density, flow


def theoretical_signal_delay_s(signals_cfg: SignalsConfig, crossing_length_m: float, ped_v0: float, clear_margin_s: float) -> float:
    """Expected pedestrian waiting time E[T_signal] under uniform arrival over fixed cycle C."""
    cycle = signals_cfg.cycle_duration_s
    t_req = crossing_length_m / max(ped_v0, 0.1) + clear_margin_s
    unusable_tail = max(0.0, t_req - signals_cfg.pedestrian_clearance_s)
    g_eff = max(0.5, signals_cfg.pedestrian_green_s - unusable_tail)
    red_eff = max(0.0, cycle - g_eff)
    return (red_eff * red_eff) / (2.0 * cycle)


def adams_tanner_gap_delay_s(total_opposing_rate_hz: float, critical_gap_s: float) -> float:
    """Analytical Adams/Tanner expected pedestrian delay [s] for Poisson opposing traffic."""
    if total_opposing_rate_hz <= 1e-9:
        return 0.0
    theta = total_opposing_rate_hz * critical_gap_s
    if theta > 15.0:
        return float("inf")
    if theta < 1e-5:
        # Second-order Taylor expansion avoids 0/0 cancellation
        return 0.5 * total_opposing_rate_hz * (critical_gap_s ** 2)
    return (math.exp(theta) - 1.0 - theta) / total_opposing_rate_hz


def theoretical_gap_acceptance_curve(
    gap_grid_s: np.ndarray,
    crossing_length_m: float,
    ped_v0: float,
    ped_h: float,
    gap_cfg: GapAcceptanceConfig,
) -> Tuple[np.ndarray, float, float]:
    """Evaluate hard-feasibility + logistic gap acceptance curve P_acc(g | i).

    Returns:
        probs: Acceptance probability array (0 below t_feasible).
        t_feasible: Hard feasibility threshold T_cross + t_safe [s].
        g_crit: Individual critical gap T_cross + h_i [s].
    """
    t_cross = crossing_length_m / max(ped_v0, 0.1) + gap_cfg.clear_margin_s
    t_feasible = t_cross + gap_cfg.safe_margin_s
    g_crit = t_cross + ped_h

    g_arr = np.asarray(gap_grid_s, dtype=float)
    exponent = np.clip(-(g_arr - g_crit) / gap_cfg.logistic_scale_s, -60.0, 60.0)
    logistic = 1.0 / (1.0 + np.exp(exponent))
    probs = np.where(g_arr >= t_feasible, logistic, 0.0)
    return probs, t_feasible, g_crit
