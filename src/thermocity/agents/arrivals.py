"""Stochastic Poisson arrival processes and truncated normal heterogeneity sampling."""

from __future__ import annotations

import numpy as np
from scipy.stats import truncnorm


def sample_truncated_normal(
    rng: np.random.Generator,
    mean: float,
    std: float,
    low: float,
    high: float,
) -> float:
    """Sample a scalar from a truncated normal distribution using a single uniform draw."""
    if std <= 0.0 or high <= low:
        return float(np.clip(mean, low, high))
    a = (low - mean) / std
    b = (high - mean) / std
    u = float(rng.uniform(0.0, 1.0))
    return float(truncnorm.ppf(u, a, b, loc=mean, scale=std))


def sample_poisson_arrivals(
    rng: np.random.Generator,
    rate_hz: float,
    dt_s: float,
) -> int:
    """Sample homogeneous Poisson arrival count in interval dt_s."""
    if rate_hz <= 0.0 or dt_s <= 0.0:
        return 0
    return int(rng.poisson(rate_hz * dt_s))
