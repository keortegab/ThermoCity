"""Reduced economic models, symmetric equilibria, analytical Jacobian, stability, and logistic alternatives (Areas 6-7)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Dict, Tuple

import numpy as np
from scipy.integrate import solve_ivp

from thermocity.analysis.symmetry import compute_distribution_metrics
from thermocity.config import QUADRANTS


@dataclass(frozen=True)
class ReducedEconomyParams:
    """Symmetric parameter set for the 4-store reduced analytical model."""

    total_demand_rate_lambda_hz: float  # Lambda [customers/s]
    attractiveness_exponent_a: float  # a [-]
    revenue_per_purchase_p: float  # p [credits/customer]
    fixed_cost_c0: float  # c_0 [credits/s]
    proportional_cost_c1: float  # c_1 [credits/s]
    ref_profit_p_ref: float  # P_ref [credits/s]
    adaptation_rate_epsilon_inv_s: float  # epsilon [1/s]
    w_ref_m2: float = 100.0  # W_ref [m^2]


@dataclass(frozen=True)
class SymmetricStabilityResult:
    """Analytical equilibrium, Jacobian matrix, eigenvalues, and critical threshold."""

    exists_positive_equilibrium: bool
    w_star: float | None
    q_star_hz: float | None
    jacobian: np.ndarray | None
    lambda_sym: float | None
    lambda_asym: float | None
    critical_a_c: float | None
    is_symmetric_mode_stable: bool | None
    is_asymmetric_mode_stable: bool | None
    regime_label: str


def reduced_demand_shares(w: np.ndarray, a_exp: float) -> np.ndarray:
    """Compute choice shares P_j = w_j^a / sum_k w_k^a."""
    w_arr = np.maximum(np.asarray(w, dtype=float), 1e-12)
    if a_exp == 0.0:
        return np.full(4, 0.25, dtype=float)
    # Log-domain softmax prevents overflow for large w or a
    log_w = a_exp * np.log(w_arr)
    log_w -= np.max(log_w)
    weights = np.exp(log_w)
    return weights / float(np.sum(weights))


def reduced_profit_rhs(w: np.ndarray, params: ReducedEconomyParams) -> np.ndarray:
    """Right-hand side dw_j/dt = epsilon * w_j * P_j(w) / P_ref of the profit-based reduced model."""
    w_arr = np.maximum(np.asarray(w, dtype=float), 0.0)
    shares = reduced_demand_shares(w_arr, params.attractiveness_exponent_a)
    q = params.total_demand_rate_lambda_hz * shares
    profit = params.revenue_per_purchase_p * q - params.fixed_cost_c0 - params.proportional_cost_c1 * w_arr
    return params.adaptation_rate_epsilon_inv_s * w_arr * (profit / params.ref_profit_p_ref)


def analyze_symmetric_stability(params: ReducedEconomyParams) -> SymmetricStabilityResult:
    """Compute exact symmetric equilibrium w*, 4x4 Jacobian, eigenvalues, and critical threshold a_c."""
    p = params.revenue_per_purchase_p
    lam = params.total_demand_rate_lambda_hz
    c0 = params.fixed_cost_c0
    c1 = params.proportional_cost_c1
    eps = params.adaptation_rate_epsilon_inv_s
    p_ref = params.ref_profit_p_ref
    a = params.attractiveness_exponent_a

    if lam <= 0.0 or p <= 0.0:
        return SymmetricStabilityResult(
            exists_positive_equilibrium=False,
            w_star=None,
            q_star_hz=None,
            jacobian=None,
            lambda_sym=None,
            lambda_asym=None,
            critical_a_c=None,
            is_symmetric_mode_stable=None,
            is_asymmetric_mode_stable=None,
            regime_label="Sin demanda o ingresos positivos (sin equilibrio interior)",
        )

    a_c = 1.0 - (4.0 * c0) / (p * lam)
    if c1 <= 0.0 or (p * lam / 4.0) <= c0:
        return SymmetricStabilityResult(
            exists_positive_equilibrium=False,
            w_star=None,
            q_star_hz=lam / 4.0,
            jacobian=None,
            lambda_sym=None,
            lambda_asym=None,
            critical_a_c=a_c,
            is_symmetric_mode_stable=None,
            is_asymmetric_mode_stable=None,
            regime_label="Inviable: ingreso simétrico pΛ/4 ≤ c₀ (sin equilibrio positivo)",
        )

    w_star = (p * lam / 4.0 - c0) / c1
    q_star = lam / 4.0

    # Analytical 4x4 Jacobian at w = (w*, w*, w*, w*)
    diag_val = (eps / p_ref) * ((3.0 * a * p * lam) / 16.0 - c1 * w_star)
    off_val = -(eps / p_ref) * ((a * p * lam) / 16.0)
    jac = np.full((4, 4), off_val, dtype=float)
    np.fill_diagonal(jac, diag_val)

    lam_sym = -(eps * w_star * c1) / p_ref
    lam_asym = (eps / p_ref) * ((p * lam / 4.0) * (a - 1.0) + c0)

    sym_stable = lam_sym < 0.0
    asym_stable = lam_asym < 0.0
    if abs(lam_asym) < 1e-15:
        regime = "Umbral crítico (λ_asym ≈ 0)"
    elif asym_stable:
        regime = "Simétrico estable (a < a_c; perturbaciones transversales decaen)"
    else:
        regime = "Ruptura de simetría (a > a_c; modos transversales inestables)"

    return SymmetricStabilityResult(
        exists_positive_equilibrium=True,
        w_star=w_star,
        q_star_hz=q_star,
        jacobian=jac,
        lambda_sym=lam_sym,
        lambda_asym=lam_asym,
        critical_a_c=a_c,
        is_symmetric_mode_stable=sym_stable,
        is_asymmetric_mode_stable=asym_stable,
        regime_label=regime,
    )


def numerical_jacobian(rhs_fn: Callable[[np.ndarray], np.ndarray], w: np.ndarray, eps: float = 1e-6) -> np.ndarray:
    """Central finite-difference Jacobian used to verify analytical Jacobian formulas."""
    w0 = np.asarray(w, dtype=float)
    n = len(w0)
    jac = np.zeros((n, n), dtype=float)
    for j in range(n):
        step = np.zeros(n, dtype=float)
        h = eps * max(1.0, abs(w0[j]))
        step[j] = h
        jac[:, j] = (rhs_fn(w0 + step) - rhs_fn(w0 - step)) / (2.0 * h)
    return jac


@dataclass(frozen=True)
class ReducedTrajectoryResult:
    """Trajectory of the 4-store reduced economic model."""

    model_label: str
    times_s: np.ndarray
    w_series: np.ndarray  # shape (T, 4)
    q_series_hz: np.ndarray  # shape (T, 4)
    profit_series: np.ndarray  # shape (T, 4)
    productivity_series: np.ndarray  # shape (T, 4)
    shares_series: np.ndarray  # shape (T, 4)
    entropy_series: np.ndarray
    herfindahl_series: np.ndarray
    symmetry_m_series: np.ndarray


def _collect_trajectory_metrics(
    model_label: str,
    t_eval: np.ndarray,
    w_traj: np.ndarray,
    params: ReducedEconomyParams,
    c0_override: float | None = None,
) -> ReducedTrajectoryResult:
    c0 = params.fixed_cost_c0 if c0_override is None else c0_override
    n_t = len(t_eval)
    q_arr = np.zeros((n_t, 4), dtype=float)
    prof_arr = np.zeros((n_t, 4), dtype=float)
    pi_arr = np.zeros((n_t, 4), dtype=float)
    sh_arr = np.zeros((n_t, 4), dtype=float)
    s_norm = np.zeros(n_t, dtype=float)
    herf = np.zeros(n_t, dtype=float)
    m_ord = np.zeros(n_t, dtype=float)

    for idx in range(n_t):
        wj = np.maximum(w_traj[idx], 1e-12)
        shares = reduced_demand_shares(wj, params.attractiveness_exponent_a)
        q = params.total_demand_rate_lambda_hz * shares
        prof = params.revenue_per_purchase_p * q - c0 - params.proportional_cost_c1 * wj
        pi = q / (params.w_ref_m2 * wj)
        q_arr[idx] = q
        prof_arr[idx] = prof
        pi_arr[idx] = pi
        sh_arr[idx] = shares

        dist = compute_distribution_metrics({name: float(val) for name, val in zip(QUADRANTS, q)})
        s_norm[idx] = float("nan") if dist.normalized_entropy is None else dist.normalized_entropy
        herf[idx] = float("nan") if dist.herfindahl_index is None else dist.herfindahl_index
        m_ord[idx] = float("nan") if dist.symmetry_order_m is None else dist.symmetry_order_m

    return ReducedTrajectoryResult(
        model_label=model_label,
        times_s=t_eval,
        w_series=w_traj,
        q_series_hz=q_arr,
        profit_series=prof_arr,
        productivity_series=pi_arr,
        shares_series=sh_arr,
        entropy_series=s_norm,
        herfindahl_series=herf,
        symmetry_m_series=m_ord,
    )


def solve_reduced_profit_ode(
    w0: np.ndarray,
    params: ReducedEconomyParams,
    t_span: Tuple[float, float],
    t_eval: np.ndarray,
) -> ReducedTrajectoryResult:
    """Integrate the profit-based reduced ODE system dw_j/dt = epsilon * w_j * P_j / P_ref."""
    sol = solve_ivp(
        fun=lambda _t, y: reduced_profit_rhs(y, params),
        t_span=t_span,
        y0=np.asarray(w0, dtype=float),
        t_eval=t_eval,
        method="RK45",
        rtol=1e-8,
        atol=1e-10,
    )
    w_traj = sol.y.T
    return _collect_trajectory_metrics("Modelo reducido (beneficio neto)", sol.t, w_traj, params)


# ---------------------------------------------------------------------------
# Alternative Logistic Growth Formulations: dW_j/dt = epsilon * (D_j - K * W_j) * W_j
# ---------------------------------------------------------------------------

def solve_logistic_option_a(
    w0_norm: np.ndarray,
    params: ReducedEconomyParams,
    t_span: Tuple[float, float],
    t_eval: np.ndarray,
) -> ReducedTrajectoryResult:
    """Option A: Exact algebraic reparameterization of the profit model in physical area W_j [m^2].

    D_j = (p*Q_j - c_0)/P_ref [-], K = c_1/(P_ref * W_ref) [m^-2].
    """
    W_ref = params.w_ref_m2
    K_phys = params.proportional_cost_c1 / (params.ref_profit_p_ref * W_ref)

    def rhs(_t: float, W: np.ndarray) -> np.ndarray:
        W_pos = np.maximum(W, 0.0)
        w_norm = W_pos / W_ref
        shares = reduced_demand_shares(w_norm, params.attractiveness_exponent_a)
        q = params.total_demand_rate_lambda_hz * shares
        D = (params.revenue_per_purchase_p * q - params.fixed_cost_c0) / params.ref_profit_p_ref
        return params.adaptation_rate_epsilon_inv_s * (D - K_phys * W_pos) * W_pos

    sol = solve_ivp(rhs, t_span, np.asarray(w0_norm, dtype=float) * W_ref, t_eval=t_eval, rtol=1e-8, atol=1e-10)
    w_norm_traj = sol.y.T / W_ref
    return _collect_trajectory_metrics("Logística Opción A (equivalencia beneficio)", sol.t, w_norm_traj, params)


def solve_logistic_option_b(
    w0_norm: np.ndarray,
    params: ReducedEconomyParams,
    alpha_d_s_per_cust: float,
    k_sat_inv_m2: float,
    t_span: Tuple[float, float],
    t_eval: np.ndarray,
) -> ReducedTrajectoryResult:
    """Option B: Demand-coupled logistic growth without fixed cost (c_0 = 0).

    D_j(W) = alpha_D * Q_j(W) [-], K > 0 [m^-2]. Symmetric equilibrium W* = alpha_D * Lambda / (4K), a_c = 1.
    """
    W_ref = params.w_ref_m2

    def rhs(_t: float, W: np.ndarray) -> np.ndarray:
        W_pos = np.maximum(W, 0.0)
        shares = reduced_demand_shares(W_pos / W_ref, params.attractiveness_exponent_a)
        q = params.total_demand_rate_lambda_hz * shares
        D = alpha_d_s_per_cust * q
        return params.adaptation_rate_epsilon_inv_s * (D - k_sat_inv_m2 * W_pos) * W_pos

    sol = solve_ivp(rhs, t_span, np.asarray(w0_norm, dtype=float) * W_ref, t_eval=t_eval, rtol=1e-8, atol=1e-10)
    w_norm_traj = sol.y.T / W_ref
    return _collect_trajectory_metrics(
        "Logística Opción B (acoplada a Q_j, c₀=0, a_c=1)", sol.t, w_norm_traj, params, c0_override=0.0
    )


def solve_logistic_option_c_verhulst(
    W0_m2: np.ndarray,
    d_const: np.ndarray,
    k_sat_inv_m2: float,
    epsilon_inv_s: float,
    t_eval: np.ndarray,
) -> np.ndarray:
    """Option C: Closed-form decoupled Verhulst logistic solution for constant exogenous D_j."""
    W0 = np.asarray(W0_m2, dtype=float)
    D = np.asarray(d_const, dtype=float)
    t = np.asarray(t_eval, dtype=float)[:, None]
    W_star = D / k_sat_inv_m2
    ratio = (W_star / np.maximum(W0, 1e-12)) - 1.0
    return W_star[None, :] / (1.0 + ratio[None, :] * np.exp(-epsilon_inv_s * D[None, :] * t))
