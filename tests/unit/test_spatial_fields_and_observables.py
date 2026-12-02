"""Unit tests for normalized spatial fields, flux, lane metrics, and distribution indicators."""

import numpy as np

from thermocity.analysis import compute_distribution_metrics
from thermocity.observables import compute_flux_divergence, compute_spatial_fields


def test_spatial_density_kernel_normalization_and_flux_distinction():
    # Case 1: 3 moving agents -> density integrates to 3.0 and flux magnitude > 0
    moving_agents = [
        {"x": 1.625, "y": -20.0, "vx": 0.0, "vy": 10.0},
        {"x": -1.625, "y": 15.0, "vx": 0.0, "vy": -8.0},
        {"x": 58.0, "y": -1.625, "vx": 5.0, "vy": 0.0},  # Near outer boundary
    ]
    field_mov = compute_spatial_fields(
        moving_agents,
        species="vehicles",
        time_s=10.0,
        domain_min_m=-60.0,
        domain_max_m=60.0,
        resolution_m=1.0,
        kernel_width_m=2.0,
    )
    assert np.isclose(field_mov.integrated_agent_count, 3.0, atol=1e-6)
    assert np.max(field_mov.flux_magnitude) > 0.1
    assert field_mov.resolution_m == 1.0
    assert field_mov.kernel_width_m == 2.0

    # Case 2: 3 stopped agents at same cluster -> high density, ZERO flux!
    stopped_agents = [
        {"x": 1.625, "y": -8.0, "vx": 0.0, "vy": 0.0},
        {"x": 1.625, "y": -14.5, "vx": 0.0, "vy": 0.0},
        {"x": 1.625, "y": -21.0, "vx": 0.0, "vy": 0.0},
    ]
    field_stop = compute_spatial_fields(
        stopped_agents,
        species="vehicles",
        time_s=20.0,
        domain_min_m=-60.0,
        domain_max_m=60.0,
        resolution_m=1.0,
        kernel_width_m=2.0,
    )
    assert np.isclose(field_stop.integrated_agent_count, 3.0, atol=1e-6)
    assert np.max(field_stop.density) > 0.03
    assert np.allclose(field_stop.flux_magnitude, 0.0)
    div = compute_flux_divergence(field_stop)
    assert np.allclose(div, 0.0)


def test_spatial_resolution_consistency():
    agents = [{"x": -4.25, "y": 12.0, "vx": 0.0, "vy": -1.3}]
    f_1m = compute_spatial_fields(agents, "pedestrians", 0.0, -60.0, 60.0, resolution_m=1.0, kernel_width_m=2.0)
    f_05m = compute_spatial_fields(agents, "pedestrians", 0.0, -60.0, 60.0, resolution_m=0.5, kernel_width_m=2.0)
    assert np.isclose(f_1m.integrated_agent_count, 1.0, atol=1e-6)
    assert np.isclose(f_05m.integrated_agent_count, 1.0, atol=1e-6)
    assert abs(float(np.max(f_1m.density)) - float(np.max(f_05m.density))) < 0.005


def test_commercial_distribution_indicators():
    # Zero purchases -> undefined (None), never zero
    d_zero = compute_distribution_metrics({"NW": 0.0, "NE": 0.0, "SE": 0.0, "SW": 0.0})
    assert d_zero.shares is None
    assert d_zero.normalized_entropy is None
    assert d_zero.herfindahl_index is None
    assert d_zero.symmetry_order_m is None

    # Exact symmetric distribution
    d_sym = compute_distribution_metrics({"NW": 25.0, "NE": 25.0, "SE": 25.0, "SW": 25.0})
    assert np.isclose(d_sym.normalized_entropy, 1.0)
    assert np.isclose(d_sym.herfindahl_index, 0.25)
    assert np.isclose(d_sym.symmetry_order_m, 0.0)
    assert d_sym.dominant_store is None

    # Complete concentration
    d_mono = compute_distribution_metrics({"NW": 40.0, "NE": 0.0, "SE": 0.0, "SW": 0.0})
    assert np.isclose(d_mono.normalized_entropy, 0.0)
    assert np.isclose(d_mono.herfindahl_index, 1.0)
    assert np.isclose(d_mono.symmetry_order_m, 1.0)
    assert d_mono.dominant_store == "NW"
