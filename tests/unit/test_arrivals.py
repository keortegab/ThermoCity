"""Verification tests for Poisson arrivals and independent RNG stream derivation."""

import numpy as np

from thermocity.agents.arrivals import sample_poisson_arrivals, sample_truncated_normal
from thermocity.config import derive_rng_streams


def test_poisson_arrival_statistics():
    streams = derive_rng_streams(42)
    rate_hz = 0.25
    dt_s = 0.05
    total_time = 2000.0
    n_steps = int(total_time / dt_s)
    total = sum(sample_poisson_arrivals(streams.vehicle_arrivals, rate_hz, dt_s) for _ in range(n_steps))
    expected = rate_hz * total_time
    std = np.sqrt(expected)
    assert abs(total - expected) < 3.5 * std


def test_truncated_normal_stays_within_bounds():
    streams = derive_rng_streams(99)
    samples = [
        sample_truncated_normal(streams.agent_heterogeneity, 11.1, 1.0, 8.0, 13.9)
        for _ in range(500)
    ]
    assert min(samples) >= 8.0
    assert max(samples) <= 13.9
    assert abs(np.mean(samples) - 11.1) < 0.25


def test_rng_streams_are_reproducible_and_independent():
    s1 = derive_rng_streams(12345)
    s2 = derive_rng_streams(12345)
    s3 = derive_rng_streams(99999)

    assert s1.stream_seeds == s2.stream_seeds
    assert s1.stream_seeds != s3.stream_seeds
    assert s1.vehicle_arrivals.random() == s2.vehicle_arrivals.random()
    assert s1.vehicle_arrivals.random() != s1.pedestrian_arrivals.random()
