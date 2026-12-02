"""Analytical foundations and reduced-model theory subpackage (independent of agent engine)."""

from thermocity.theory.choice_and_queues import (
    MM1KAnalyticalResult,
    compare_inclusive_cost_normalization,
    solve_mm1k_stationary,
)
from thermocity.theory.contrast import (
    TheorySimulationContrast,
    contrast_from_simulation_result,
    contrast_reduced_theory_with_run,
    extract_reduced_params_from_config,
)
from thermocity.theory.reduced_economy import (
    ReducedEconomyParams,
    ReducedTrajectoryResult,
    SymmetricStabilityResult,
    analyze_symmetric_stability,
    numerical_jacobian,
    reduced_demand_shares,
    reduced_profit_rhs,
    solve_logistic_option_a,
    solve_logistic_option_b,
    solve_logistic_option_c_verhulst,
    solve_reduced_profit_ode,
)
from thermocity.theory.stochastic_transport import (
    adams_tanner_gap_delay_s,
    exponential_interarrival_pdf,
    idm_equilibrium_spacing,
    idm_fundamental_diagram,
    poisson_pmf,
    theoretical_gap_acceptance_curve,
    theoretical_signal_delay_s,
)

__all__ = [
    "MM1KAnalyticalResult",
    "ReducedEconomyParams",
    "ReducedTrajectoryResult",
    "SymmetricStabilityResult",
    "TheorySimulationContrast",
    "adams_tanner_gap_delay_s",
    "analyze_symmetric_stability",
    "compare_inclusive_cost_normalization",
    "contrast_from_simulation_result",
    "contrast_reduced_theory_with_run",
    "exponential_interarrival_pdf",
    "extract_reduced_params_from_config",
    "idm_equilibrium_spacing",
    "idm_fundamental_diagram",
    "numerical_jacobian",
    "poisson_pmf",
    "reduced_demand_shares",
    "reduced_profit_rhs",
    "solve_logistic_option_a",
    "solve_logistic_option_b",
    "solve_logistic_option_c_verhulst",
    "solve_mm1k_stationary",
    "solve_reduced_profit_ode",
    "theoretical_gap_acceptance_curve",
    "theoretical_signal_delay_s",
]
