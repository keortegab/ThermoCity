"""Normalized Gaussian kernel spatial density and vector flux field estimators."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Mapping

import numpy as np


@dataclass(frozen=True)
class SpatialFieldResult:
    """Discretized 2D spatial density and vector flux fields with metadata."""

    species: str
    time_s: float
    x_centers: np.ndarray  # Shape (nx,)
    y_centers: np.ndarray  # Shape (ny,)
    density: np.ndarray  # Shape (ny, nx) [agents / m^2]
    flux_x: np.ndarray  # Shape (ny, nx) [agents / (m * s)]
    flux_y: np.ndarray  # Shape (ny, nx) [agents / (m * s)]
    resolution_m: float
    kernel_width_m: float
    domain_min_m: float
    domain_max_m: float

    @property
    def flux_magnitude(self) -> np.ndarray:
        return np.hypot(self.flux_x, self.flux_y)

    @property
    def integrated_agent_count(self) -> float:
        cell_area = self.resolution_m * self.resolution_m
        return float(np.sum(self.density) * cell_area)


def compute_spatial_fields(
    agents: Iterable[Mapping[str, Any]],
    species: str,
    time_s: float,
    domain_min_m: float,
    domain_max_m: float,
    resolution_m: float,
    kernel_width_m: float,
) -> SpatialFieldResult:
    """Compute kernel-smoothed spatial density rho(x, t) and flux J(x, t).

    Uses a Gaussian kernel K_h truncated at 4.5*h and normalized over the discretized
    domain grid cells so integral(rho dA) matches the agent count inside the domain.
    """
    n_cells = max(1, int(round((domain_max_m - domain_min_m) / resolution_m)))
    edges = np.linspace(domain_min_m, domain_max_m, n_cells + 1)
    centers = 0.5 * (edges[:-1] + edges[1:])
    cell_area = resolution_m * resolution_m

    density = np.zeros((n_cells, n_cells), dtype=float)
    flux_x = np.zeros((n_cells, n_cells), dtype=float)
    flux_y = np.zeros((n_cells, n_cells), dtype=float)

    h = float(kernel_width_m)
    inv_2h2 = 1.0 / (2.0 * h * h)
    stencil_half = int(math.ceil((4.5 * h) / resolution_m))

    for agent in agents:
        ax = float(agent["x"])
        ay = float(agent["y"])
        vx = float(agent["vx"])
        vy = float(agent["vy"])

        if ax < domain_min_m or ax > domain_max_m or ay < domain_min_m or ay > domain_max_m:
            continue

        ix_c = int(round((ax - centers[0]) / resolution_m))
        iy_c = int(round((ay - centers[0]) / resolution_m))

        ix0 = max(0, ix_c - stencil_half)
        ix1 = min(n_cells, ix_c + stencil_half + 1)
        iy0 = max(0, iy_c - stencil_half)
        iy1 = min(n_cells, iy_c + stencil_half + 1)
        if ix0 >= ix1 or iy0 >= iy1:
            continue

        dx = centers[ix0:ix1] - ax
        dy = centers[iy0:iy1] - ay
        kx = np.exp(-(dx * dx) * inv_2h2)
        ky = np.exp(-(dy * dy) * inv_2h2)
        kernel = np.outer(ky, kx)  # shape (ny_sub, nx_sub)

        mass = float(np.sum(kernel)) * cell_area
        if mass <= 0.0:
            continue
        kernel /= mass

        density[iy0:iy1, ix0:ix1] += kernel
        flux_x[iy0:iy1, ix0:ix1] += vx * kernel
        flux_y[iy0:iy1, ix0:ix1] += vy * kernel

    return SpatialFieldResult(
        species=species,
        time_s=time_s,
        x_centers=centers,
        y_centers=centers,
        density=density,
        flux_x=flux_x,
        flux_y=flux_y,
        resolution_m=resolution_m,
        kernel_width_m=kernel_width_m,
        domain_min_m=domain_min_m,
        domain_max_m=domain_max_m,
    )
