"""Explicit event-based single-server finite queue (M/M/1/K reference) processing."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Dict

import numpy as np

from thermocity.agents.pedestrian import Pedestrian
from thermocity.commerce.establishment import EstablishmentState

if TYPE_CHECKING:
    from thermocity.simulation.events import EventLog


def _sample_service_duration(est: EstablishmentState, rng: np.random.Generator) -> float:
    return float(rng.exponential(1.0 / est.service_rate_mu))


def handle_store_arrival(
    ped: Pedestrian,
    est: EstablishmentState,
    time_s: float,
    rng_service: np.random.Generator,
    event_log: EventLog,
    on_exit: Callable[[Pedestrian], None],
) -> None:
    """Process a pedestrian physically arriving at their chosen establishment."""
    est.physical_arrivals += 1
    est.block_arrivals += 1
    ped.arrival_at_store_time = time_s

    event_log.record(
        time_s,
        "store_arrival",
        agent_id=ped.agent_id,
        agent_type="pedestrian",
        establishment_id=est.establishment_id,
        occupancy=est.occupancy,
        capacity_k=est.capacity_k,
    )

    if (not est.is_open) or est.is_full:
        est.lost_demand += 1
        est.block_lost_demand += 1
        reason = "closed" if not est.is_open else "queue_full"
        event_log.record(
            time_s,
            "demand_lost",
            agent_id=ped.agent_id,
            agent_type="pedestrian",
            establishment_id=est.establishment_id,
            reason=reason,
            occupancy=est.occupancy,
            capacity_k=est.capacity_k,
        )
        on_exit(ped)
        return

    # Enter finite queue system
    est.queue_entries += 1
    est.block_queue_entries += 1
    ped.velocity = np.zeros(2, dtype=float)
    event_log.record(
        time_s,
        "queue_entered",
        agent_id=ped.agent_id,
        agent_type="pedestrian",
        establishment_id=est.establishment_id,
        occupancy_after=est.occupancy + 1,
        capacity_k=est.capacity_k,
    )

    if est.in_service_ped_id is None:
        dur = _sample_service_duration(est, rng_service)
        est.in_service_ped_id = ped.agent_id
        ped.service_end_time = time_s + dur
        ped.state = "in_service"
        est.queue_wait_times_s.append(0.0)
        est.service_times_s.append(dur)
    else:
        est.waiting_queue.append(ped.agent_id)
        ped.state = "in_queue"


def step_establishment_services(
    establishments: Dict[str, EstablishmentState],
    pedestrians_by_id: Dict[int, Pedestrian],
    time_s: float,
    rng_service: np.random.Generator,
    event_log: EventLog,
    on_exit: Callable[[Pedestrian], None],
) -> None:
    """Advance service completions and dispatch next waiting customer in FIFO order."""
    for est in establishments.values():
        while est.in_service_ped_id is not None:
            curr_ped = pedestrians_by_id.get(est.in_service_ped_id)
            if curr_ped is None or curr_ped.service_end_time is None:
                est.in_service_ped_id = None
                break
            if curr_ped.service_end_time > time_s + 1e-9:
                break

            # Complete current customer's service -> count as completed purchase
            est.purchases_completed += 1
            est.block_purchases_completed += 1
            total_store_time = time_s - (curr_ped.arrival_at_store_time or time_s)
            event_log.record(
                time_s,
                "purchase_completed",
                agent_id=curr_ped.agent_id,
                agent_type="pedestrian",
                establishment_id=est.establishment_id,
                total_store_time_s=total_store_time,
            )
            on_exit(curr_ped)

            # Start next waiting customer in queue if present
            if est.waiting_queue:
                next_id = est.waiting_queue.popleft()
                next_ped = pedestrians_by_id.get(next_id)
                if next_ped is None:
                    est.in_service_ped_id = None
                else:
                    wait_q = max(0.0, time_s - (next_ped.arrival_at_store_time or time_s))
                    dur = _sample_service_duration(est, rng_service)
                    est.in_service_ped_id = next_id
                    next_ped.service_end_time = time_s + dur
                    next_ped.state = "in_service"
                    est.queue_wait_times_s.append(wait_q)
                    est.service_times_s.append(dur)
            else:
                est.in_service_ped_id = None
