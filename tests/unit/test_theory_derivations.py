"""Unit tests validating mathematical derivations across Areas 1-8 of Fundamentos teóricos."""

import numpy as np

from thermocity.analysis import compute_distribution_metrics
from thermocity.config import load_config
from thermocity.dynamics.idm import idm_acceleration
from thermocity.theory import (
    ReducedEconomyParams,
    adams_tanner_gap_delay_s,
    analyze_symmetric_stability,
    compare_inclusive_cost_normalization,
    idm_equilibrium_spacing,
    numerical_jacobian,
    poisson_pmf,
    reduced_profit_rhs,
    solve_logistic_option_a,
    solve_logistic_option_b,
    solve_logistic_option_c_verhulst,
    solve_mm1k_stationary,
    solve_reduced_profit_ode,
    theoretical_gap_acceptance_curve,
)


def test_area1_poisson_pmf_normalization_and_mean():
    k = np.arange(0, 40)
    mu = 2.5
    pmf = poisson_pmf(k, mu)
    assert np.isclose(np.sum(pmf), 1.0, atol=1e-10)
    assert np.isclose(np.sum(k * pmf), mu, atol=1e-10)


def test_area2_idm_equilibrium_spacing_gives_zero_acceleration():
    cfg = load_config().vehicle_idm
    for v in (2.0, 6.0, 10.0):
        s_eq = float(idm_equilibrium_spacing(np.array([v]), cfg)[0])
        acc = idm_acceleration(v=v, v0=cfg.desired_speed_mean_mps, s_gap=s_eq, delta_v=0.0, cfg=cfg)
        assert abs(acc) < 1e-10


def test_area3_gap_feasibility_and_adams_tanner_limit():
    cfg = load_config()
    g_grid = np.array([1.0, 4.0, 6.5, 10.0])
    probs, t_feas, g_crit = theoretical_gap_acceptance_curve(
        g_grid, crossing_length_m=6.5, ped_v0=1.3, ped_h=1.0, gap_cfg=cfg.gap_acceptance
    )
    assert np.isclose(t_feas, 6.0)
    assert np.isclose(g_crit, 6.5)
    assert probs[0] == 0.0 and probs[1] == 0.0
    assert np.isclose(probs[2], 0.5)
    assert probs[3] > 0.99

    # Small opposing rate limit matches second-order Taylor expansion 0.5 * lam * g_c^2
    lam_small = 1e-6
    assert np.isclose(adams_tanner_gap_delay_s(lam_small, 6.0), 0.5 * lam_small * 36.0, rtol=1e-4)


def test_area4_inclusive_cost_normalization_eliminates_duplication_bias():
    res = compare_inclusive_cost_normalization(
        route_costs_store_a=[55.0, 55.0, 55.0, 55.0],
        route_costs_store_b=[55.0],
        w_a=1.0,
        w_b=1.0,
        a_exp=1.0,
        beta=0.04,
    )
    assert np.isclose(res["p_a_normalized"], 0.5, atol=1e-12)
    assert res["p_a_unnormalized"] > 0.75


def test_area5_mm1k_balance_and_littles_law():
    for lam in (0.05, 0.10, 0.25):  # rho < 1, rho == 1, rho > 1
        mu = 0.10
        cap = 8
        res = solve_mm1k_stationary(lam, mu, cap)
        assert np.isclose(np.sum(res.state_probs), 1.0, atol=1e-10)
        # Detailed balance: lam * pi_{n-1} == mu * pi_n
        for n in range(1, cap + 1):
            assert np.isclose(lam * res.state_probs[n - 1], mu * res.state_probs[n], atol=1e-10)
        # Little's Law: L == lambda_eff * W
        assert np.isclose(res.mean_occupancy, res.effective_throughput_hz * res.mean_system_time_s, atol=1e-10)


def test_area6_profit_and_logistic_options_a_b_c():
    cfg = load_config()
    params = ReducedEconomyParams(
        total_demand_rate_lambda_hz=0.20,
        attractiveness_exponent_a=1.2,
        revenue_per_purchase_p=1.0,
        fixed_cost_c0=0.01,
        proportional_cost_c1=0.02,
        ref_profit_p_ref=0.05,
        adaptation_rate_epsilon_inv_s=1.0 / 900.0,
        w_ref_m2=100.0,
    )
    w0 = np.array([1.2, 0.9, 1.0, 0.9])
    t_eval = np.linspace(0.0, 3600.0, 61)

    traj_profit = solve_reduced_profit_ode(w0, params, (0.0, 3600.0), t_eval)
    traj_opt_a = solve_logistic_option_a(w0, params, (0.0, 3600.0), t_eval)
    # Option A is an exact algebraic reparameterization of the profit model
    assert np.allclose(traj_profit.w_series, traj_opt_a.w_series, atol=1e-6)

    # Option B with symmetric initial state perturbed and a > 1 breaks symmetry (since a_c = 1 for c0 = 0)
    alpha_d = 1.0 / 0.05
    k_sat = 0.02 / (0.05 * 100.0)
    traj_opt_b = solve_logistic_option_b(w0, params, alpha_d, k_sat, (0.0, 14400.0), np.linspace(0.0, 14400.0, 50))
    assert traj_opt_b.symmetry_m_series[-1] > traj_opt_b.symmetry_m_series[0]

    # Option C (Verhulst) satisfies dW/dt = eps*(D - K*W)*W and converges to D/K
    d_const = np.array([0.8, 1.0, 1.2, 1.4])
    t_c = np.linspace(0.0, 50000.0, 200)
    w_c = solve_logistic_option_c_verhulst(w0 * 100.0, d_const, k_sat, params.adaptation_rate_epsilon_inv_s, t_c)
    assert np.allclose(w_c[-1], d_const / k_sat, rtol=1e-3)


def test_area7_equilibrium_jacobian_eigenvalues_and_stability_both_sides_of_ac():
    # With p=1.0, Lambda=0.20, c0=0.02 -> p*Lambda/4 = 0.05 > c0=0.02; w* = (0.05-0.02)/0.02 = 1.5
    # Critical threshold: a_c = 1 - 4*0.02/(1.0*0.20) = 0.60 (< 1.0!)
    base_kwargs = dict(
        total_demand_rate_lambda_hz=0.20,
        revenue_per_purchase_p=1.0,
        fixed_cost_c0=0.02,
        proportional_cost_c1=0.02,
        ref_profit_p_ref=0.05,
        adaptation_rate_epsilon_inv_s=1.0 / 600.0,
    )

    # Test below a_c (a=0.40 < 0.60) and between a_c and 1 (a=0.80 > 0.60, proving a=1 is NOT universal!)
    for a_val, expect_asym_stable in ((0.40, True), (0.80, False)):
        params = ReducedEconomyParams(attractiveness_exponent_a=a_val, **base_kwargs)
        stab = analyze_symmetric_stability(params)
        assert stab.exists_positive_equilibrium
        assert np.isclose(stab.w_star, 1.5)
        assert np.isclose(stab.critical_a_c, 0.60)

        w_eq = np.full(4, stab.w_star)
        assert np.allclose(reduced_profit_rhs(w_eq, params), 0.0, atol=1e-12)

        j_num = numerical_jacobian(lambda w: reduced_profit_rhs(w, params), w_eq)
        assert np.allclose(stab.jacobian, j_num, atol=1e-9)

        eigvals = np.sort(np.linalg.eigvals(stab.jacobian).real)
        expected_eigs = np.sort([stab.lambda_sym, stab.lambda_asym, stab.lambda_asym, stab.lambda_asym])
        assert np.allclose(eigvals, expected_eigs, atol=1e-10)
        assert stab.is_symmetric_mode_stable is True
        assert stab.is_asymmetric_mode_stable is expect_asym_stable

        # Perturbation evolution matches linear stability prediction
        w0 = np.array([1.55, 1.45, 1.50, 1.50])
        t_eval = np.linspace(0.0, 20000.0, 50)
        traj = solve_reduced_profit_ode(w0, params, (0.0, 20000.0), t_eval)
        spread_0 = np.std(traj.w_series[0])
        spread_end = np.std(traj.w_series[-1])
        if expect_asym_stable:
            assert spread_end < spread_0 * 0.2
        else:
            assert spread_end > spread_0 * 2.0


def test_area8_exact_identity_between_herfindahl_and_m():
    rng = np.random.default_rng(123)
    for _ in range(20):
        vals = rng.dirichlet([1.0, 1.0, 1.0, 1.0])
        dist = compute_distribution_metrics({q: float(v) for q, v in zip(["NW", "NE", "SE", "SW"], vals)})
        assert np.isclose(dist.symmetry_order_m ** 2, (4.0 / 3.0) * (dist.herfindahl_index - 0.25), atol=1e-12)
