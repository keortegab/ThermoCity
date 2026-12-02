"""Analytical derivations for Logit choice normalization and M/M/1/K queueing theory (Areas 4-5)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List

import numpy as np


@dataclass(frozen=True)
class MM1KAnalyticalResult:
    """Closed-form stationary solution of an M/M/1/K single-server finite queue."""

    arrival_rate_hz: float
    service_rate_hz: float
    capacity_k: int
    rho: float
    state_probs: np.ndarray  # pi_0 ... pi_K
    blocking_prob: float  # pi_K
    effective_throughput_hz: float  # lambda * (1 - pi_K)
    mean_occupancy: float  # L
    mean_system_time_s: float  # W = L / lambda_eff
    mean_queue_wait_s: float  # W_q = W - 1/mu


def solve_mm1k_stationary(arrival_rate_hz: float, service_rate_hz: float, capacity_k: int) -> MM1KAnalyticalResult:
    """Solve stationary balance equations lambda * pi_{n-1} = mu * pi_n for M/M/1/K."""
    if capacity_k < 1:
        raise ValueError("capacity_k must be >= 1")
    if service_rate_hz <= 0.0:
        raise ValueError("service_rate_hz must be > 0")
    lam = max(0.0, float(arrival_rate_hz))
    mu = float(service_rate_hz)
    rho = lam / mu

    n_states = np.arange(capacity_k + 1, dtype=float)
    if abs(rho - 1.0) < 1e-9:
        pi = np.full(capacity_k + 1, 1.0 / (capacity_k + 1), dtype=float)
    elif rho == 0.0:
        pi = np.zeros(capacity_k + 1, dtype=float)
        pi[0] = 1.0
    else:
        # Numerically safe evaluation using log/ratio normalization
        if rho < 1.0:
            pi0 = (1.0 - rho) / (1.0 - rho ** (capacity_k + 1))
            pi = pi0 * (rho ** n_states)
        else:
            # Factor out rho^K to prevent overflow for large rho and K
            inv_rho = 1.0 / rho
            rel = inv_rho ** (capacity_k - n_states)
            pi = rel / float(np.sum(rel))

    p_block = float(pi[-1])
    lam_eff = lam * (1.0 - p_block)
    mean_l = float(np.sum(n_states * pi))
    if lam_eff > 1e-12:
        mean_w = mean_l / lam_eff
        mean_wq = max(0.0, mean_w - 1.0 / mu)
    else:
        mean_w = 1.0 / mu
        mean_wq = 0.0

    return MM1KAnalyticalResult(
        arrival_rate_hz=lam,
        service_rate_hz=mu,
        capacity_k=capacity_k,
        rho=rho,
        state_probs=pi,
        blocking_prob=p_block,
        effective_throughput_hz=lam_eff,
        mean_occupancy=mean_l,
        mean_system_time_s=mean_w,
        mean_queue_wait_s=mean_wq,
    )


def compare_inclusive_cost_normalization(
    route_costs_store_a: List[float],
    route_costs_store_b: List[float],
    w_a: float,
    w_b: float,
    a_exp: float,
    beta: float,
) -> Dict[str, float]:
    """Compare normalized vs. unnormalized log-sum inclusive costs for route multiplicity demonstration."""
    def _unnorm_cstar(costs: List[float]) -> float:
        if beta <= 1e-12:
            return float(sum(costs) / len(costs))
        cmin = min(costs)
        return cmin - (1.0 / beta) * math.log(sum(math.exp(-beta * (c - cmin)) for c in costs))

    def _norm_cstar(costs: List[float]) -> float:
        if beta <= 1e-12:
            return float(sum(costs) / len(costs))
        cmin = min(costs)
        return cmin - (1.0 / beta) * math.log(sum(math.exp(-beta * (c - cmin)) for c in costs) / len(costs))

    ca_unnorm = _unnorm_cstar(route_costs_store_a)
    cb_unnorm = _unnorm_cstar(route_costs_store_b)
    ca_norm = _norm_cstar(route_costs_store_a)
    cb_norm = _norm_cstar(route_costs_store_b)

    def _prob_a(ca: float, cb: float) -> float:
        la = a_exp * math.log(w_a) - beta * ca
        lb = a_exp * math.log(w_b) - beta * cb
        m = max(la, lb)
        ea, eb = math.exp(la - m), math.exp(lb - m)
        return ea / (ea + eb)

    return {
        "c_star_a_normalized": ca_norm,
        "c_star_b_normalized": cb_norm,
        "c_star_a_unnormalized": ca_unnorm,
        "c_star_b_unnormalized": cb_unnorm,
        "p_a_normalized": _prob_a(ca_norm, cb_norm),
        "p_a_unnormalized": _prob_a(ca_unnorm, cb_unnorm),
    }
