"""Core simulation engine with interactive stepper session and reproducible batch execution."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List

import numpy as np

from thermocity.agents.arrivals import sample_poisson_arrivals, sample_truncated_normal
from thermocity.agents.pedestrian import Pedestrian
from thermocity.agents.vehicle import Vehicle
from thermocity.analysis.symmetry import compute_distribution_metrics
from thermocity.behavior.destination_choice import choose_destination_and_route
from thermocity.commerce.accounting import EconomicBlockRecord
from thermocity.commerce.establishment import EstablishmentState, build_establishments
from thermocity.commerce.evolution import step_economic_block
from thermocity.commerce.queue import handle_store_arrival, step_establishment_services
from thermocity.config import (
    APPROACHES,
    QUADRANTS,
    RNGStreams,
    ThermoCityConfig,
    derive_rng_streams,
)
from thermocity.dynamics.gap_acceptance import evaluate_unsignalized_gap
from thermocity.dynamics.idm import step_lane_vehicles
from thermocity.dynamics.signals import SignalState, evaluate_signal_state
from thermocity.dynamics.social_force import step_pedestrians_social_force
from thermocity.geometry.intersection import IntersectionGeometry, build_intersection_geometry
from thermocity.observables.transport import (
    compute_lane_densities,
    compute_lane_queue_lengths,
    compute_mean_vehicle_speed,
)
from thermocity.simulation.events import SimulationEvent
from thermocity.simulation.state import CrossingStats, SimulationState


@dataclass
class SimulationResult:
    """Structured output returned by run_simulation or SimulationSession.build_result()."""

    config: ThermoCityConfig
    geometry: IntersectionGeometry
    master_seed: int
    stream_seeds: Dict[str, int]
    events: List[SimulationEvent]
    snapshots: List[Dict[str, Any]]
    observable_series: List[Dict[str, Any]]
    final_counts: Dict[str, int]
    crossing_stats: CrossingStats
    establishments: Dict[str, EstablishmentState]
    economic_history: List[EconomicBlockRecord] = field(default_factory=list)
    no_open_alternative_exits: int = 0
    warnings: List[str] = field(default_factory=list)
    status: str = "completed"


def _portal_arm(quadrant: str) -> str:
    return {
        "NW": "N_W",
        "NE": "E_N",
        "SE": "S_E",
        "SW": "W_S",
    }[quadrant]


def _store_exit_route(quadrant: str) -> List[str]:
    return [f"store_{quadrant}", f"corner_{quadrant}", f"mid_{_portal_arm(quadrant)}", f"portal_{quadrant}"]


def _no_purchase_exit_route(portal_id: str) -> List[str]:
    return [f"portal_{portal_id}", f"mid_{_portal_arm(portal_id)}", f"portal_{portal_id}"]


def _assign_pedestrian_exit(ped: Pedestrian, store_quadrant: str, geometry: IntersectionGeometry) -> None:
    route = _store_exit_route(store_quadrant)
    ped.waypoints = route
    ped.waypoint_idx = 1
    ped.destination_id = None
    ped.active_crossing_id = None
    ped.state = "exiting"
    next_x, next_y = geometry.graph.nodes[route[1]]
    dx = next_x - float(ped.position[0])
    dy = next_y - float(ped.position[1])
    dist = math.hypot(dx, dy)
    if dist > 1e-9:
        ped.velocity = np.array([ped.desired_speed * dx / dist, ped.desired_speed * dy / dist], dtype=float)
    else:
        ped.velocity = np.zeros(2, dtype=float)


def _spawn_vehicles(
    state: SimulationState,
    config: ThermoCityConfig,
    geometry: IntersectionGeometry,
    rng_streams: RNGStreams,
) -> None:
    dt_s = config.simulation.dt_s
    idm_cfg = config.vehicle_idm

    for approach in APPROACHES:
        rate = config.arrivals.vehicle_rate_per_approach_hz[approach]
        arrivals = sample_poisson_arrivals(rng_streams.vehicle_arrivals, rate, dt_s)
        state.pending_vehicle_spawns[approach] += arrivals

        lane_id = geometry.approach_to_lane[approach]
        lane_vehicles = state.vehicles_by_lane[lane_id]

        while state.pending_vehicle_spawns[approach] > 0:
            if lane_vehicles:
                trailing = min(lane_vehicles, key=lambda v: v.s)
                if trailing.rear_s < idm_cfg.min_gap_m:
                    break
                leader_v = trailing.v
                gap_at_entry = trailing.rear_s
            else:
                leader_v = idm_cfg.desired_speed_max_mps
                gap_at_entry = 1e6

            v0 = sample_truncated_normal(
                rng_streams.agent_heterogeneity,
                idm_cfg.desired_speed_mean_mps,
                idm_cfg.desired_speed_std_mps,
                idm_cfg.desired_speed_min_mps,
                idm_cfg.desired_speed_max_mps,
            )
            init_v = min(v0, leader_v) if gap_at_entry < 20.0 else v0
            veh = Vehicle(
                agent_id=state.allocate_agent_id(),
                approach=approach,
                lane_id=lane_id,
                s=0.0,
                v=init_v,
                accel=0.0,
                desired_speed=v0,
                length_m=idm_cfg.length_m,
                entry_time=state.time_s,
                state="driving",
            )
            lane_vehicles.append(veh)
            state.pending_vehicle_spawns[approach] -= 1
            state.accounting.vehicles_entered += 1
            state.event_log.record(
                state.time_s,
                "vehicle_entered",
                agent_id=veh.agent_id,
                agent_type="vehicle",
                approach=approach,
                lane_id=lane_id,
            )


def _spawn_pedestrians(
    state: SimulationState,
    config: ThermoCityConfig,
    geometry: IntersectionGeometry,
    rng_streams: RNGStreams,
) -> None:
    dt_s = config.simulation.dt_s
    ped_cfg = config.pedestrian_social
    gap_cfg = config.gap_acceptance

    for portal_id in QUADRANTS:
        rate = config.arrivals.pedestrian_rate_per_portal_hz[portal_id]
        count = sample_poisson_arrivals(rng_streams.pedestrian_arrivals, rate, dt_s)
        portal = geometry.sidewalks.portals[portal_id]
        for _ in range(count):
            v0 = sample_truncated_normal(
                rng_streams.agent_heterogeneity,
                ped_cfg.desired_speed_mean_mps,
                ped_cfg.desired_speed_std_mps,
                ped_cfg.desired_speed_min_mps,
                ped_cfg.desired_speed_max_mps,
            )
            h_i = sample_truncated_normal(
                rng_streams.agent_heterogeneity,
                gap_cfg.gap_margin_mean_s,
                gap_cfg.gap_margin_std_s,
                gap_cfg.gap_margin_min_s,
                gap_cfg.gap_margin_max_s,
            )
            aid = state.allocate_agent_id()

            chosen_dest, chosen_route, _ = choose_destination_and_route(
                portal_id=portal_id,
                ped_v0=v0,
                ped_h=h_i,
                establishments=state.establishments,
                geometry=geometry,
                config=config,
                rng=rng_streams.destination_choice,
            )

            if chosen_dest is None or chosen_route is None:
                state.no_open_alternative_exits += 1
                route_nodes = _no_purchase_exit_route(portal_id)
                init_state = "exiting"
                route_id = "no_purchase_exit"
                state.event_log.record(
                    state.time_s,
                    "no_open_alternative",
                    agent_id=aid,
                    agent_type="pedestrian",
                    portal_id=portal_id,
                )
            else:
                est = state.establishments[chosen_dest]
                est.destinations_chosen += 1
                est.block_choices += 1
                route_nodes = list(chosen_route.waypoints)
                init_state = "walking"
                route_id = chosen_route.route_id
                state.event_log.record(
                    state.time_s,
                    "destination_chosen",
                    agent_id=aid,
                    agent_type="pedestrian",
                    portal_id=portal_id,
                    establishment_id=chosen_dest,
                    route_id=route_id,
                    total_cost_s=chosen_route.total_cost_s,
                )

            init_pos = np.array(portal.position, dtype=float)
            next_x, next_y = geometry.graph.nodes[route_nodes[1]]
            dx = next_x - float(init_pos[0])
            dy = next_y - float(init_pos[1])
            norm_d = math.hypot(dx, dy)
            init_vel = np.array([v0 * dx / norm_d, v0 * dy / norm_d], dtype=float) if norm_d > 1e-9 else np.zeros(2, dtype=float)

            ped = Pedestrian(
                agent_id=aid,
                portal_id=portal_id,
                position=init_pos,
                velocity=init_vel,
                desired_speed=v0,
                gap_margin_h=h_i,
                radius=ped_cfg.personal_radius_m,
                waypoints=route_nodes,
                waypoint_idx=1,
                state=init_state,
                destination_id=chosen_dest,
                route_id=route_id,
                entry_time=state.time_s,
            )
            state.pedestrians.append(ped)
            state.pedestrians_by_id[aid] = ped
            state.accounting.pedestrians_entered += 1
            state.event_log.record(
                state.time_s,
                "pedestrian_entered",
                agent_id=ped.agent_id,
                agent_type="pedestrian",
                portal_id=portal_id,
            )


def _update_vehicle_crossing_occupancy(
    state: SimulationState,
    geometry: IntersectionGeometry,
) -> None:
    """Track vehicle entries/exits across all 8 pedestrian crossings for PET conflict proxies."""
    for cid, crossing in geometry.crossings.items():
        active_set = state.veh_in_crossing.setdefault(cid, set())
        now_inside: set[int] = set()
        for lane_id in crossing.lanes_crossed:
            c_start, c_end = crossing.lane_conflict_s[lane_id]
            for veh in state.vehicles_by_lane[lane_id]:
                if veh.s >= c_start and veh.rear_s <= c_end:
                    now_inside.add(veh.agent_id)
                    if veh.agent_id not in active_set:
                        if cid in state.last_ped_exit_crossing:
                            pet = state.time_s - state.last_ped_exit_crossing[cid]
                            state.crossing_stats.pet_proxies_s.append(pet)
                            state.event_log.record(
                                state.time_s,
                                "conflict_pet",
                                agent_id=veh.agent_id,
                                agent_type="vehicle",
                                crossing_id=cid,
                                follower="vehicle",
                                pet_proxy_s=pet,
                            )

        exited_vehs = active_set - now_inside
        if exited_vehs:
            state.last_veh_exit_crossing[cid] = state.time_s
        state.veh_in_crossing[cid] = now_inside


def _try_start_crossing(
    ped: Pedestrian,
    crossing_id: str,
    state: SimulationState,
    config: ThermoCityConfig,
    geometry: IntersectionGeometry,
    signal_state: SignalState,
    rng_streams: RNGStreams,
) -> None:
    crossing = geometry.crossings[crossing_id]
    gap_cfg = config.gap_acceptance

    if crossing.kind == "signalized":
        t_needed = crossing.length_m / ped.desired_speed + gap_cfg.clear_margin_s
        if signal_state.pedestrian_green and signal_state.pedestrian_total_clear_window_s >= t_needed:
            wait_s = max(0.0, state.time_s - (ped.wait_start_time or state.time_s))
            ped.total_wait_time_s += wait_s
            state.crossing_stats.pedestrian_wait_times_s.append(wait_s)
            state.crossing_stats.signalized_crossings += 1
            if crossing_id in state.last_veh_exit_crossing:
                pet = state.time_s - state.last_veh_exit_crossing[crossing_id]
                state.crossing_stats.pet_proxies_s.append(pet)
                state.event_log.record(
                    state.time_s,
                    "conflict_pet",
                    agent_id=ped.agent_id,
                    agent_type="pedestrian",
                    crossing_id=crossing_id,
                    follower="pedestrian",
                    pet_proxy_s=pet,
                )
            ped.waypoint_idx += 1
            ped.state = "crossing"
            ped.active_crossing_id = crossing_id
            ped.crossing_start_time = state.time_s
            state.event_log.record(
                state.time_s,
                "crossing_started",
                agent_id=ped.agent_id,
                agent_type="pedestrian",
                crossing_id=crossing_id,
                kind="signalized",
                wait_time_s=wait_s,
            )
        return

    eval_res = evaluate_unsignalized_gap(
        crossing=crossing,
        ped_desired_speed=ped.desired_speed,
        ped_gap_margin_h=ped.gap_margin_h,
        vehicles_by_lane=state.vehicles_by_lane,
        lanes=geometry.lanes,
        signal_state=signal_state,
        signals_cfg=config.signals,
        idm_cfg=config.vehicle_idm,
        gap_cfg=gap_cfg,
    )

    has_approaching = any(x is not None for x in eval_res.gap_signature)
    if eval_res.gap_s <= 0.0:
        ped.last_gap_signature = None
        return

    if has_approaching and ped.last_gap_signature == eval_res.gap_signature:
        return

    state.crossing_stats.gaps_offered += 1
    state.event_log.record(
        state.time_s,
        "gap_offered",
        agent_id=ped.agent_id,
        agent_type="pedestrian",
        crossing_id=crossing_id,
        gap_s=eval_res.gap_s,
        feasible=eval_res.feasible,
        critical_gap_s=eval_res.critical_gap_s,
    )

    if not eval_res.feasible:
        state.crossing_stats.gaps_infeasible += 1
        state.crossing_stats.gaps_rejected += 1
        if has_approaching:
            ped.last_gap_signature = eval_res.gap_signature
        state.event_log.record(
            state.time_s,
            "gap_rejected",
            agent_id=ped.agent_id,
            agent_type="pedestrian",
            crossing_id=crossing_id,
            gap_s=eval_res.gap_s,
            reason="infeasible",
        )
        return

    u = float(rng_streams.gap_acceptance.uniform(0.0, 1.0))
    if u < eval_res.acceptance_prob:
        state.crossing_stats.gaps_accepted += 1
        wait_s = max(0.0, state.time_s - (ped.wait_start_time or state.time_s))
        ped.total_wait_time_s += wait_s
        state.crossing_stats.pedestrian_wait_times_s.append(wait_s)
        state.crossing_stats.unsignalized_crossings += 1
        if eval_res.ttc_proxy_s is not None:
            state.crossing_stats.ttc_proxies_s.append(eval_res.ttc_proxy_s)
        if crossing_id in state.last_veh_exit_crossing:
            pet = state.time_s - state.last_veh_exit_crossing[crossing_id]
            state.crossing_stats.pet_proxies_s.append(pet)
            state.event_log.record(
                state.time_s,
                "conflict_pet",
                agent_id=ped.agent_id,
                agent_type="pedestrian",
                crossing_id=crossing_id,
                follower="pedestrian",
                pet_proxy_s=pet,
            )

        ped.waypoint_idx += 1
        ped.state = "crossing"
        ped.active_crossing_id = crossing_id
        ped.crossing_start_time = state.time_s
        ped.last_gap_signature = None
        state.event_log.record(
            state.time_s,
            "gap_accepted",
            agent_id=ped.agent_id,
            agent_type="pedestrian",
            crossing_id=crossing_id,
            gap_s=eval_res.gap_s,
            acceptance_prob=eval_res.acceptance_prob,
            ttc_proxy_s=eval_res.ttc_proxy_s,
        )
        state.event_log.record(
            state.time_s,
            "crossing_started",
            agent_id=ped.agent_id,
            agent_type="pedestrian",
            crossing_id=crossing_id,
            kind="unsignalized",
            wait_time_s=wait_s,
            ttc_proxy_s=eval_res.ttc_proxy_s,
        )
    else:
        state.crossing_stats.gaps_rejected += 1
        if has_approaching:
            ped.last_gap_signature = eval_res.gap_signature
        state.event_log.record(
            state.time_s,
            "gap_rejected",
            agent_id=ped.agent_id,
            agent_type="pedestrian",
            crossing_id=crossing_id,
            gap_s=eval_res.gap_s,
            acceptance_prob=eval_res.acceptance_prob,
            reason="probabilistic",
        )


def _process_pedestrian_decisions_and_waypoints(
    state: SimulationState,
    config: ThermoCityConfig,
    geometry: IntersectionGeometry,
    signal_state: SignalState,
    rng_streams: RNGStreams,
) -> None:
    tol_m = config.pedestrian_social.waypoint_tolerance_m
    remaining: List[Pedestrian] = []

    for ped in state.pedestrians:
        if ped.state in ("in_queue", "in_service"):
            remaining.append(ped)
            continue

        if ped.state in ("waiting_signal", "waiting_gap"):
            assert ped.active_crossing_id is not None
            _try_start_crossing(ped, ped.active_crossing_id, state, config, geometry, signal_state, rng_streams)
            remaining.append(ped)
            continue

        target = ped.current_target_node
        if target is None:
            ped.state = "exited"
            ped.exit_time = state.time_s
            state.accounting.pedestrians_exited += 1
            state.pedestrians_by_id.pop(ped.agent_id, None)
            state.event_log.record(
                state.time_s,
                "pedestrian_exited",
                agent_id=ped.agent_id,
                agent_type="pedestrian",
                portal_id=ped.portal_id,
            )
            continue

        tx, ty = geometry.graph.nodes[target]
        dist = math.hypot(tx - float(ped.position[0]), ty - float(ped.position[1]))
        reach_tol = 0.20 if ped.state == "crossing" else tol_m
        if dist <= reach_tol:
            if ped.state == "crossing" and ped.active_crossing_id is not None:
                cid = ped.active_crossing_id
                cross_dur = max(0.0, state.time_s - (ped.crossing_start_time or state.time_s))
                state.crossing_stats.pedestrian_crossing_times_s.append(cross_dur)
                state.last_ped_exit_crossing[cid] = state.time_s
                state.event_log.record(
                    state.time_s,
                    "crossing_completed",
                    agent_id=ped.agent_id,
                    agent_type="pedestrian",
                    crossing_id=cid,
                    crossing_duration_s=cross_dur,
                )
                ped.active_crossing_id = None
                ped.crossing_start_time = None
                ped.state = "walking" if ped.destination_id is not None else "exiting"

            if ped.waypoint_idx >= len(ped.waypoints) - 1:
                if ped.destination_id is not None:
                    dest_id = ped.destination_id
                    est = state.establishments[dest_id]
                    handle_store_arrival(
                        ped=ped,
                        est=est,
                        time_s=state.time_s,
                        rng_service=rng_streams.commerce_service,
                        event_log=state.event_log,
                        on_exit=lambda p, q=dest_id: _assign_pedestrian_exit(p, q, geometry),
                    )
                    remaining.append(ped)
                    continue

                ped.waypoint_idx += 1
                ped.state = "exited"
                ped.exit_time = state.time_s
                state.accounting.pedestrians_exited += 1
                state.pedestrians_by_id.pop(ped.agent_id, None)
                state.event_log.record(
                    state.time_s,
                    "pedestrian_exited",
                    agent_id=ped.agent_id,
                    agent_type="pedestrian",
                    portal_id=ped.portal_id,
                )
                continue

            curr_node = ped.waypoints[ped.waypoint_idx]
            next_node = ped.waypoints[ped.waypoint_idx + 1]
            edge = geometry.graph.edges[(curr_node, next_node)]

            if edge.crossing_id is not None:
                ped.position = geometry.sidewalks.clamp_to_sidewalk(ped.position, radius=0.0)
                ped.velocity = np.zeros(2, dtype=float)
                ped.active_crossing_id = edge.crossing_id
                ped.wait_start_time = state.time_s
                ped.last_gap_signature = None
                ped.state = "waiting_signal" if edge.kind == "signalized_crossing" else "waiting_gap"
                _try_start_crossing(ped, edge.crossing_id, state, config, geometry, signal_state, rng_streams)
            else:
                ped.waypoint_idx += 1

        remaining.append(ped)

    state.pedestrians = remaining


def _remove_exited_vehicles(
    state: SimulationState,
    geometry: IntersectionGeometry,
) -> None:
    for lane_id, vehicles in state.vehicles_by_lane.items():
        lane = geometry.lanes[lane_id]
        kept: List[Vehicle] = []
        for veh in vehicles:
            if veh.s >= lane.length_m:
                veh.state = "exited"
                veh.exit_time = state.time_s
                state.accounting.vehicles_exited += 1
                state.event_log.record(
                    state.time_s,
                    "vehicle_exited",
                    agent_id=veh.agent_id,
                    agent_type="vehicle",
                    lane_id=lane_id,
                )
            else:
                kept.append(veh)
        state.vehicles_by_lane[lane_id] = kept


def _record_observable_sample(
    state: SimulationState,
    geometry: IntersectionGeometry,
    signal_state: SignalState,
    flow_window_s: float = 60.0,
) -> None:
    t = state.time_s
    # Prune section passage timestamps older than rolling flow_window_s
    t_cutoff = t - flow_window_s
    eff_win = min(max(t, 1e-6), flow_window_s)
    section_flows: Dict[str, float] = {}
    for lane_id, q in state.section_passage_times.items():
        while q and q[0] <= t_cutoff:
            q.popleft()
        section_flows[lane_id] = len(q) / eff_win if t > 0.0 else 0.0

    lane_densities = compute_lane_densities(state.vehicles_by_lane, geometry.lanes)
    lane_queues = compute_lane_queue_lengths(state.vehicles_by_lane, geometry.lanes)
    mean_v_speed = compute_mean_vehicle_speed(state.vehicles_by_lane)

    waits = state.crossing_stats.pedestrian_wait_times_s
    mean_wait = float(np.mean(waits)) if waits else float("nan")

    dist_metrics = compute_distribution_metrics(
        {eid: float(est.purchases_completed) for eid, est in state.establishments.items()}
    )

    row: Dict[str, Any] = {
        "time_s": round(t, 6),
        "signal_phase": signal_state.phase_name,
        "vehicles_present": state.total_vehicles_present,
        "pedestrians_present": state.total_pedestrians_present,
        "mean_veh_speed_mps": float("nan") if mean_v_speed is None else mean_v_speed,
        "sig_crossings_cum": state.crossing_stats.signalized_crossings,
        "unsig_crossings_cum": state.crossing_stats.unsignalized_crossings,
        "gaps_offered_cum": state.crossing_stats.gaps_offered,
        "gaps_accepted_cum": state.crossing_stats.gaps_accepted,
        "mean_ped_wait_s": mean_wait,
        "entropy_norm": float("nan") if dist_metrics.normalized_entropy is None else dist_metrics.normalized_entropy,
        "herfindahl": float("nan") if dist_metrics.herfindahl_index is None else dist_metrics.herfindahl_index,
        "symmetry_order_m": float("nan") if dist_metrics.symmetry_order_m is None else dist_metrics.symmetry_order_m,
    }
    for lane_id in ("NB", "SB", "EB", "WB"):
        row[f"lane_density_{lane_id}"] = lane_densities[lane_id]
        row[f"section_flow_{lane_id}"] = section_flows[lane_id]
        row[f"veh_queue_{lane_id}"] = lane_queues[lane_id]

    for eid in QUADRANTS:
        est = state.establishments[eid]
        row[f"{eid}_w"] = est.w
        row[f"{eid}_choices"] = est.destinations_chosen
        row[f"{eid}_arrivals"] = est.physical_arrivals
        row[f"{eid}_queue_entries"] = est.queue_entries
        row[f"{eid}_current_occupancy"] = est.current_occupancy
        row[f"{eid}_purchases"] = est.purchases_completed
        row[f"{eid}_lost_demand"] = est.lost_demand

    state.observable_series.append(row)


def _capture_snapshot(
    state: SimulationState,
    geometry: IntersectionGeometry,
    signal_state: SignalState,
) -> Dict[str, Any]:
    veh_records = []
    for lane_id, vehs in state.vehicles_by_lane.items():
        lane = geometry.lanes[lane_id]
        for v in vehs:
            pos = lane.position_at(v.s)
            vel = lane.velocity_vector(v.v)
            veh_records.append(
                {
                    "agent_id": v.agent_id,
                    "lane_id": lane_id,
                    "x": float(pos[0]),
                    "y": float(pos[1]),
                    "vx": float(vel[0]),
                    "vy": float(vel[1]),
                    "speed": float(v.v),
                    "s": float(v.s),
                }
            )
    ped_records = [
        {
            "agent_id": p.agent_id,
            "x": float(p.position[0]),
            "y": float(p.position[1]),
            "vx": float(p.velocity[0]),
            "vy": float(p.velocity[1]),
            "speed": p.speed,
            "state": p.state,
            "destination_id": p.destination_id,
            "active_crossing_id": p.active_crossing_id,
        }
        for p in state.pedestrians
    ]
    est_records = {
        eid: {
            "w": est.w,
            "is_open": est.is_open,
            "current_occupancy": est.current_occupancy,
            "current_waiting": est.current_waiting_count,
            "capacity_k": est.capacity_k,
            "service_rate_mu_hz": est.service_rate_mu,
            "cumulative_choices": est.destinations_chosen,
            "cumulative_arrivals": est.physical_arrivals,
            "cumulative_queue_entries": est.queue_entries,
            "cumulative_purchases": est.purchases_completed,
            "cumulative_lost_demand": est.lost_demand,
        }
        for eid, est in state.establishments.items()
    }
    return {
        "time_s": round(state.time_s, 6),
        "signal_phase": signal_state.phase_name,
        "lane_green": dict(signal_state.lane_green),
        "pedestrian_green": signal_state.pedestrian_green,
        "vehicles": veh_records,
        "pedestrians": ped_records,
        "establishments": est_records,
    }


class SimulationSession:
    """Incremental simulation runner supporting step/pause/resume in UI without altering physics."""

    def __init__(self, config: ThermoCityConfig, seed: int | None = None) -> None:
        self.config = config
        self.master_seed = int(config.simulation.seed if seed is None else seed)
        self.rng_streams = derive_rng_streams(self.master_seed)
        self.geometry = build_intersection_geometry(config.geometry)
        self.state = SimulationState(establishments=build_establishments(config.commerce))
        self.warnings: List[str] = []

        self.dt_s = config.simulation.dt_s
        self.total_steps = int(round(config.simulation.total_duration_s / self.dt_s))
        self.snap_stride = max(1, int(round(config.simulation.snapshot_dt_s / self.dt_s)))
        self.obs_stride = max(1, int(round(config.simulation.observable_dt_s / self.dt_s)))
        self.econ_stride = max(1, int(round(config.simulation.economic_block_dt_s / self.dt_s)))
        self.econ_block_dt = self.econ_stride * self.dt_s
        self.econ_block_idx = 0
        self.current_step = 0

    @property
    def is_finished(self) -> bool:
        return self.current_step >= self.total_steps

    @property
    def progress_fraction(self) -> float:
        return min(1.0, self.current_step / max(1, self.total_steps))

    def step_one(self) -> None:
        """Advance exactly one microscopic step dt_s in the deterministic 8-step order."""
        if self.is_finished:
            return

        step = self.current_step
        self.state.step_idx = step
        self.state.time_s = step * self.dt_s

        # 1. Update traffic signals
        signal_state = evaluate_signal_state(self.state.time_s, self.config.signals)
        self.state.signal_state = signal_state

        # 2. Stochastic open-boundary arrivals
        _spawn_vehicles(self.state, self.config, self.geometry, self.rng_streams)
        _spawn_pedestrians(self.state, self.config, self.geometry, self.rng_streams)

        # 3. Vehicular longitudinal IDM dynamics + section passage recording
        pre_s: Dict[int, float] = {}
        for lane_vehicles in self.state.vehicles_by_lane.values():
            for veh in lane_vehicles:
                pre_s[veh.agent_id] = veh.s

        for lane_id, lane_vehicles in self.state.vehicles_by_lane.items():
            lane = self.geometry.lanes[lane_id]
            step_lane_vehicles(
                lane_vehicles,
                stop_line_s=lane.stop_line_s,
                stop_active=signal_state.is_lane_stop_active(lane_id),
                cfg=self.config.vehicle_idm,
                dt_s=self.dt_s,
            )
            # Record stop-line section passages for vehicular section flow q_l
            for veh in lane_vehicles:
                s_old = pre_s.get(veh.agent_id, veh.s)
                if s_old <= lane.stop_line_s < veh.s:
                    self.state.section_passage_times[lane_id].append(self.state.time_s)

        _update_vehicle_crossing_occupancy(self.state, self.geometry)
        _remove_exited_vehicles(self.state, self.geometry)

        # 4. Pedestrian decisions, crossing initiation, and social force movement
        _process_pedestrian_decisions_and_waypoints(
            self.state, self.config, self.geometry, signal_state, self.rng_streams
        )
        step_pedestrians_social_force(
            self.state.pedestrians,
            geometry=self.geometry,
            cfg=self.config.pedestrian_social,
            dt_s=self.dt_s,
        )

        # 5. Process commercial queue service completions
        step_establishment_services(
            establishments=self.state.establishments,
            pedestrians_by_id=self.state.pedestrians_by_id,
            time_s=self.state.time_s,
            rng_service=self.rng_streams.commerce_service,
            event_log=self.state.event_log,
            on_exit=lambda p: _assign_pedestrian_exit(p, p.destination_id or p.portal_id, self.geometry),
        )

        # 6-7. Record observables and spatial snapshots at configured cadences
        if step % self.obs_stride == 0:
            _record_observable_sample(self.state, self.geometry, signal_state)
        if step % self.snap_stride == 0:
            self.state.snapshots.append(_capture_snapshot(self.state, self.geometry, signal_state))

        # 8. Economic update strictly at completion of each Delta T_e block
        if (step + 1) % self.econ_stride == 0:
            self.econ_block_idx += 1
            block_end_time = (step + 1) * self.dt_s
            block_records = step_economic_block(
                establishments=self.state.establishments,
                block_idx=self.econ_block_idx,
                time_s=block_end_time,
                block_dt_s=self.econ_block_dt,
                cfg=self.config.commerce,
                event_log=self.state.event_log,
            )
            self.state.economic_history.extend(block_records)

        self.current_step += 1

    def step_for(self, duration_s: float) -> int:
        """Advance by duration_s (or until total_duration_s) and return steps executed."""
        steps_req = max(1, int(round(duration_s / self.dt_s)))
        done = 0
        while done < steps_req and not self.is_finished:
            self.step_one()
            done += 1
        return done

    def build_result(self) -> SimulationResult:
        final_counts = {
            "vehicles_entered": self.state.accounting.vehicles_entered,
            "vehicles_exited": self.state.accounting.vehicles_exited,
            "vehicles_present": self.state.total_vehicles_present,
            "pedestrians_entered": self.state.accounting.pedestrians_entered,
            "pedestrians_exited": self.state.accounting.pedestrians_exited,
            "pedestrians_present": self.state.total_pedestrians_present,
        }
        status = "completed" if self.is_finished else "paused"
        return SimulationResult(
            config=self.config,
            geometry=self.geometry,
            master_seed=self.master_seed,
            stream_seeds=self.rng_streams.stream_seeds,
            events=self.state.event_log.events,
            snapshots=self.state.snapshots,
            observable_series=self.state.observable_series,
            final_counts=final_counts,
            crossing_stats=self.state.crossing_stats,
            establishments=self.state.establishments,
            economic_history=self.state.economic_history,
            no_open_alternative_exits=self.state.no_open_alternative_exits,
            warnings=self.warnings,
            status=status,
        )


def run_simulation(config: ThermoCityConfig, seed: int | None = None) -> SimulationResult:
    """Execute a deterministic ThermoCity simulation from t=0 to total_duration_s."""
    session = SimulationSession(config=config, seed=seed)
    session.step_for(config.simulation.total_duration_s)
    return session.build_result()
