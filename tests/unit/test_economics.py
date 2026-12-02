"""Unit tests for economic block accounting, exponential size updates, closure, and convergence."""

import math
import numpy as np

from thermocity.commerce import build_establishments, compute_block_accounting, step_economic_block
from thermocity.config import load_config
from thermocity.simulation.events import EventLog


def test_accounting_depends_strictly_on_completed_purchases():
    cfg = load_config().commerce
    est = build_establishments(cfg)["NW"]
    est.block_choices = 10
    est.block_arrivals = 8
    est.block_queue_entries = 7
    est.block_purchases_completed = 3
    est.block_lost_demand = 1

    acct = compute_block_accounting(est, block_dt_s=60.0)
    assert np.isclose(acct["purchase_rate_q_hz"], 3.0 / 60.0)
    assert np.isclose(acct["revenue_rate"], est.revenue_per_purchase * (3.0 / 60.0))
    assert np.isclose(acct["operating_cost_rate"], 0.01 + 0.02 * 1.0)
    assert np.isclose(acct["net_profit_rate"], acct["revenue_rate"] - acct["operating_cost_rate"])
    assert np.isclose(acct["productivity_pi"], (3.0 / 60.0) / (100.0 * 1.0))

    # Zero purchases -> zero revenue even with many choices/arrivals
    est.block_purchases_completed = 0
    acct_zero = compute_block_accounting(est, block_dt_s=60.0)
    assert acct_zero["revenue_rate"] == 0.0
    assert acct_zero["net_profit_rate"] < 0.0


def test_exponential_update_preserves_positivity_and_triggers_irreversible_closure():
    cfg = load_config().with_overrides(
        {
            "commerce": {
                "initial_size_w": {"NW": 0.25, "NE": 1.0, "SE": 1.0, "SW": 1.0},
                "fixed_cost_per_s": {"NW": 0.5, "NE": 0.01, "SE": 0.01, "SW": 0.01},
                "adaptation_rate_epsilon_inv_s": 0.05,
                "close_threshold_w": 0.10,
            }
        }
    ).commerce
    ests = build_establishments(cfg)
    log = EventLog()

    # Block 1: NW loses money and drops below 0.10 while staying strictly positive
    step_economic_block(ests, block_idx=1, time_s=60.0, block_dt_s=60.0, cfg=cfg, event_log=log)
    nw = ests["NW"]
    assert nw.w > 0.0
    assert nw.w <= 0.10
    assert not nw.is_open
    assert log.count_by_type("establishment_closed") == 1

    # Block 2: even with high hypothetical purchases, closed store stays closed and w does not change
    w_closed = nw.w
    nw.block_purchases_completed = 100
    step_economic_block(ests, block_idx=2, time_s=120.0, block_dt_s=60.0, cfg=cfg, event_log=log)
    assert nw.w == w_closed
    assert not nw.is_open


def test_economic_block_update_converges_with_smaller_block_dt():
    base_cfg = load_config().commerce

    def integrate_constant_rate(block_dt: float, total_t: float = 600.0) -> float:
        cfg = base_cfg.model_copy(update={"adaptation_rate_epsilon_inv_s": 1.0 / 600.0})
        est = build_establishments(cfg)["NW"]
        log = EventLog()
        n_blocks = int(round(total_t / block_dt))
        rate_q = 0.08  # constant 0.08 customers/s
        for b in range(1, n_blocks + 1):
            est.block_purchases_completed = rate_q * block_dt  # exact rate for numerical convergence check
            step_economic_block({"NW": est}, b, b * block_dt, block_dt, cfg, log)
        return est.w

    w_60 = integrate_constant_rate(60.0)
    w_10 = integrate_constant_rate(10.0)
    w_1 = integrate_constant_rate(1.0)
    err_60 = abs(w_60 - w_1)
    err_10 = abs(w_10 - w_1)
    assert err_10 < err_60 / 4.0
    assert abs(w_10 - w_1) < 1e-2
