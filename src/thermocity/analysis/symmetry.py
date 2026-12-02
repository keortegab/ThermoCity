"""Commercial distribution indicators: shares, normalized entropy, Herfindahl, and symmetry-breaking order."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict

from thermocity.config import QUADRANTS


@dataclass(frozen=True)
class CommercialDistributionMetrics:
    """Collective distribution metrics computed from store purchase rates or counts."""

    total_purchases: float
    shares: Dict[str, float] | None
    normalized_entropy: float | None  # S_norm in [0, 1]
    herfindahl_index: float | None  # H in [0.25, 1]
    symmetry_order_m: float | None  # m in [0, 1]
    dominant_store: str | None


def compute_distribution_metrics(values_by_store: Dict[str, float]) -> CommercialDistributionMetrics:
    """Compute p_j, S_norm, H, and symmetry-breaking order m.

    Per MATHEMATICAL_MODEL.md Sec. 14: when total purchases <= 0, shares, entropy,
    Herfindahl, and m are reported as undefined (None), never as zero.
    """
    ordered = [max(0.0, float(values_by_store.get(q, 0.0))) for q in QUADRANTS]
    total = sum(ordered)
    if total <= 0.0:
        return CommercialDistributionMetrics(
            total_purchases=0.0,
            shares=None,
            normalized_entropy=None,
            herfindahl_index=None,
            symmetry_order_m=None,
            dominant_store=None,
        )

    shares_list = [v / total for v in ordered]
    shares = {q: p for q, p in zip(QUADRANTS, shares_list)}

    entropy = -sum(p * math.log(p) for p in shares_list if p > 0.0) / math.log(4.0)
    herfindahl = sum(p * p for p in shares_list)
    m_order = math.sqrt((4.0 / 3.0) * sum((p - 0.25) ** 2 for p in shares_list))

    max_val = max(ordered)
    leaders = [q for q, v in zip(QUADRANTS, ordered) if v == max_val]
    dominant = leaders[0] if len(leaders) == 1 else None

    return CommercialDistributionMetrics(
        total_purchases=total,
        shares=shares,
        normalized_entropy=entropy,
        herfindahl_index=herfindahl,
        symmetry_order_m=m_order,
        dominant_store=dominant,
    )
