"""Vector flux field convenience accessors and divergence diagnostics."""

from __future__ import annotations

from typing import Any, Iterable, Mapping

import numpy as np

from thermocity.observables.density import SpatialFieldResult, compute_spatial_fields


def compute_flux_field(
    agents: Iterable[Mapping[str, Any]],
    species: str,
    time_s: float,
    domain_min_m: float,
    domain_max_m: float,
    resolution_m: float,
    kernel_width_m: float,
) -> SpatialFieldResult:
    """Compute both density and vector flux fields J_alpha(x, t) = sum v_n K_h(x - x_n)."""
    return compute_spatial_fields(
        agents=agents,
        species=species,
        time_s=time_s,
        domain_min_m=domain_min_m,
        domain_max_m=domain_max_m,
        resolution_m=resolution_m,
        kernel_width_m=kernel_width_m,
    )


def compute_flux_divergence(field: SpatialFieldResult) -> np.ndarray:
    """Approximate 2D spatial divergence div(J) using central finite differences."""
    d_jx_dx = np.gradient(field.flux_x, field.resolution_m, axis=1)
    d_jy_dy = np.gradient(field.flux_y, field.resolution_m, axis=0)
    return d_jx_dx + d_jy_dy
