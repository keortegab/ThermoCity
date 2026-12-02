"""Motor físico consolidado y optimizado para ThermoCity Lab.

Reutiliza las bases científicas del paquete `thermocity` (geometría, IDM, semáforos,
aceptación de brechas, elección Logit, colas M/M/1/K, contabilidad y evolución
económica) e introduce correcciones documentadas para el movimiento peatonal y el
rendimiento en simulaciones interactivas prolongadas:

1. Filtrado de rutas redundantes (n_cross == min_cross): evita que un peatón cruce
   la calle dos veces solo para regresar a la tienda de su propia esquina de origen.
2. Enrutamiento alrededor de esquinas de edificios en aceras en L: impide bloqueos
   geométricos cuando el siguiente waypoint está en el brazo perpendicular.
3. Zonas de espera en bordillos y tolerancia de cruce por plano de acera: distribuye
   peatones esperando a lo largo del ancho del paso peatonal (2 m) y evita bloqueos
   en nodos puntuales de bordillo o tras completar el cruce.
4. Hash espacial 2D O(N) para fuerzas sociales y caché por paso para intervalos de
   brechas vehiculares, evitando degradación cuadrática con muchos agentes.
5. Muestreo rápido de normal truncada mediante `statistics.NormalDist.inv_cdf`.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import math
from statistics import NormalDist
import time
from typing import Any, Deque, Dict, List, Tuple

import numpy as np

from thermocity_lab import REPO_ROOT, ensure_thermocity_path

ensure_thermocity_path()

from thermocity.agents.arrivals import sample_poisson_arrivals  # noqa: E402
from thermocity.agents.pedestrian import Pedestrian  # noqa: E402
from thermocity.agents.vehicle import Vehicle  # noqa: E402
from thermocity.analysis.symmetry import compute_distribution_metrics  # noqa: E402
from thermocity.behavior.destination_choice import choose_destination_and_route  # noqa: E402
from thermocity.commerce.accounting import EconomicBlockRecord  # noqa: E402
from thermocity.commerce.establishment import EstablishmentState, build_establishments  # noqa: E402
from thermocity.commerce.evolution import step_economic_block  # noqa: E402
from thermocity.commerce.queue import handle_store_arrival, step_establishment_services  # noqa: E402
from thermocity.config import (  # noqa: E402
    APPROACHES,
    QUADRANTS,
    PedestrianSocialConfig,
    RNGStreams,
    ThermoCityConfig,
    derive_rng_streams,
    load_config as _load_base_config,
)
from thermocity.dynamics.gap_acceptance import (  # noqa: E402
    GapEvaluation,
    predict_crossing_occupancy_intervals,
)
from thermocity.dynamics.idm import step_lane_vehicles  # noqa: E402
from thermocity.dynamics.signals import SignalState, evaluate_signal_state  # noqa: E402
from thermocity.geometry.crossings import CrossingSegment  # noqa: E402
from thermocity.geometry.intersection import IntersectionGeometry, build_intersection_geometry  # noqa: E402
from thermocity.observables.density import compute_spatial_fields  # noqa: E402
from thermocity.observables.transport import (  # noqa: E402
    compute_lane_densities,
    compute_lane_queue_lengths,
    compute_mean_vehicle_speed,
)
from thermocity.simulation.engine import SimulationResult  # noqa: E402
from thermocity.simulation.events import EventLog  # noqa: E402
from thermocity.simulation.state import CrossingStats, SimulationState  # noqa: E402

_STD_NORMAL = NormalDist(0.0, 1.0)
_DEG_TO_RAD = math.pi / 180.0
_NON_PRESENT_STATES = frozenset({"in_queue", "in_service", "exited", "lost_demand"})
_MOVING_STATES = frozenset({"walking", "crossing", "exiting"})
_WAITING_STATES = frozenset({"waiting_signal", "waiting_gap"})
_QUAD_SIGNS = {"NW": (-1.0, 1.0), "NE": (1.0, 1.0), "SE": (1.0, -1.0), "SW": (-1.0, -1.0)}


def load_baseline_config() -> ThermoCityConfig:
    """Load config/baseline.yaml reliably regardless of current working directory."""
    return _load_base_config(REPO_ROOT / "config" / "baseline.yaml")


def safe_with_overrides(cfg: ThermoCityConfig, updates: Dict[str, Any]) -> ThermoCityConfig:
    """Apply nested dict overrides while auto-clamping transient_window_s <= total_duration_s."""
    patched = dict(updates)
    sim_upd = patched.get("simulation")
    if isinstance(sim_upd, dict) and "total_duration_s" in sim_upd and "transient_window_s" not in sim_upd:
        sim_copy = dict(sim_upd)
        sim_copy["transient_window_s"] = min(cfg.simulation.transient_window_s, float(sim_copy["total_duration_s"]))
        patched["simulation"] = sim_copy
    return cfg.with_overrides(patched)


class BoundedEventLog(EventLog):
    """Drop-in EventLog keeping at most `max_events` recent events to prevent unbounded memory growth."""

    def __init__(self, max_events: int | None = 25000) -> None:
        super().__init__()
        self._max_events = max_events

    def record(
        self,
        time_s: float,
        event_type: str,
        agent_id: int | None = None,
        agent_type: str | None = None,
        **details: Any,
    ) -> None:
        if self._max_events is not None and len(self._events) >= self._max_events:
            trim = max(1, self._max_events // 4)
            del self._events[:trim]
        super().record(
            time_s,
            event_type,
            agent_id=agent_id,
            agent_type=agent_type,
            **details,
        )


def sample_truncated_normal_fast(
    rng: np.random.Generator,
    mean: float,
    std: float,
    low: float,
    high: float,
) -> float:
    """Fast exact inverse-CDF sampler for truncated normal distributions."""
    if std <= 0.0 or high <= low:
        return float(max(low, min(high, mean)))
    cdf_low = _STD_NORMAL.cdf((low - mean) / std)
    cdf_high = _STD_NORMAL.cdf((high - mean) / std)
    span = cdf_high - cdf_low
    if span <= 1e-12:
        return float(max(low, min(high, mean)))
    u = float(rng.uniform(0.0, 1.0))
    p = min(1.0 - 1e-15, max(1e-15, cdf_low + u * span))
    val = mean + std * _STD_NORMAL.inv_cdf(p)
    return float(max(low, min(high, val)))


def prepare_clean_route_cache(geometry: IntersectionGeometry) -> None:
    """Pre-populate the route cache filtering out redundant double-crossing round trips.

    Keeps only routes whose crossing count equals the minimum crossings required between
    portal_id and store_id (e.g. 0 crossings when store is on the same corner).
    Preserves C4 rotational symmetry while preventing loops across traffic and back.
    """
    graph = geometry.graph
    for allow_unsig in (True, False):
        for origin in QUADRANTS:
            origin_node = f"portal_{origin}"
            for target in QUADRANTS:
                target_node = f"store_{target}"
                cache_key = (origin_node, target_node, allow_unsig, 2, 1.65)
                # Force fresh enumeration into raw_paths via uncached temporary call if needed
                graph._route_cache.pop(cache_key, None)
                routes = graph.enumerate_routes(
                    origin_node=origin_node,
                    target_node=target_node,
                    allow_unsignalized=allow_unsig,
                    max_crossings=2,
                    max_length_factor=1.65,
                )
                if routes:
                    min_cross = min(
                        sum(1 for e in graph.route_edges(r) if e.crossing_id is not None)
                        for r in routes
                    )
                    filtered = [
                        r for r in routes
                        if sum(1 for e in graph.route_edges(r) if e.crossing_id is not None) == min_cross
                    ]
                    if filtered:
                        graph._route_cache[cache_key] = filtered


def _portal_arm(quadrant: str) -> str:
    return {"NW": "N_W", "NE": "E_N", "SE": "S_E", "SW": "W_S"}[quadrant]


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
        ped.velocity[0] = ped.desired_speed * dx / dist
        ped.velocity[1] = ped.desired_speed * dy / dist
    else:
        ped.velocity[0] = 0.0
        ped.velocity[1] = 0.0


def _ped_curb_slot_offset(ped_id: int, crossing: CrossingSegment, radius: float) -> float:
    """Deterministic lateral offset along crosswalk width so waiting pedestrians line up abreast."""
    max_off = max(0.0, 0.5 * crossing.width_m - radius - 0.10)
    slot = ((ped_id * 2654435761) % 7 - 3) / 3.0  # in [-1, +1]
    return slot * max_off


def _effective_target_xy(
    ped: Pedestrian,
    geometry: IntersectionGeometry,
) -> Tuple[float, float]:
    """Compute unobstructed target coordinates (handling building corners and curb slots)."""
    target_node = ped.current_target_node
    if target_node is None:
        return float(ped.position[0]), float(ped.position[1])

    tx, ty = geometry.graph.nodes[target_node]
    px = float(ped.position[0])
    py = float(ped.position[1])

    if ped.state == "crossing":
        return tx, ty

    sidewalks = geometry.sidewalks
    outer_sw = sidewalks.outer_sidewalk_m
    sw_mid = sidewalks.road_half_width_m + 0.5 * sidewalks.sidewalk_width_m

    # If pedestrian and target lie in the same quadrant on perpendicular sidewalk legs,
    # steer around the inner sidewalk corner hub so the building wall never blocks them.
    same_x_side = (px >= 0.0 and tx >= 0.0) or (px <= 0.0 and tx <= 0.0)
    same_y_side = (py >= 0.0 and ty >= 0.0) or (py <= 0.0 and ty <= 0.0)
    if same_x_side and same_y_side:
        ax, ay = abs(px), abs(py)
        atx, aty = abs(tx), abs(ty)
        if (ax > outer_sw + 0.05 and aty > outer_sw + 0.05) or (ay > outer_sw + 0.05 and atx > outer_sw + 0.05):
            sx = 1.0 if (px + tx) >= 0.0 else -1.0
            sy = 1.0 if (py + ty) >= 0.0 else -1.0
            return sx * sw_mid, sy * sw_mid

    # If heading to a curb whose next edge is a crossing, aim for deterministic lateral slot
    if target_node.startswith("curb_") and ped.waypoint_idx + 1 < len(ped.waypoints):
        next_node = ped.waypoints[ped.waypoint_idx + 1]
        edge = geometry.graph.edges.get((target_node, next_node))
        if edge is not None and edge.crossing_id is not None:
            cseg = geometry.crossings[edge.crossing_id]
            off = _ped_curb_slot_offset(ped.agent_id, cseg, ped.radius)
            if cseg.axis_crossed == "NS":
                return tx, ty + off
            return tx + off, ty

    return tx, ty


def step_pedestrians_social_force_fast(
    pedestrians: List[Pedestrian],
    geometry: IntersectionGeometry,
    cfg: PedestrianSocialConfig,
    dt_s: float,
) -> None:
    """O(N) spatial-hashed social force update with corner steering & non-blocking curb queues."""
    active: List[Pedestrian] = []
    present: List[Pedestrian] = []
    for p in pedestrians:
        if p.state in _MOVING_STATES:
            active.append(p)
            present.append(p)
        elif p.state not in _NON_PRESENT_STATES:
            present.append(p)

    n_active = len(active)
    if n_active == 0:
        return

    sidewalks = geometry.sidewalks
    crossings = geometry.crossings

    amp_soc = cfg.repulsion_amplitude_mps2
    range_soc = cfg.repulsion_range_m
    cutoff_extra = 5.0 * range_soc
    tau = cfg.relaxation_time_s
    max_accel = cfg.max_accel_mps2
    amp_obs = cfg.obstacle_repulsion_amplitude_mps2
    range_obs = cfg.obstacle_repulsion_range_m

    max_r = max((p.radius for p in present), default=cfg.personal_radius_m)
    cell_size = max(1.0, 2.0 * max_r + cutoff_extra)
    inv_cell = 1.0 / cell_size

    # Build 2D spatial hash grid for all present pedestrians
    grid: Dict[Tuple[int, int], List[int]] = {}
    n_present = len(present)
    pres_id = [0] * n_present
    pres_x = [0.0] * n_present
    pres_y = [0.0] * n_present
    pres_vx = [0.0] * n_present
    pres_vy = [0.0] * n_present
    pres_r = [0.0] * n_present
    pres_wait = [False] * n_present

    for j, p in enumerate(present):
        px = float(p.position[0])
        py = float(p.position[1])
        pres_id[j] = p.agent_id
        pres_x[j] = px
        pres_y[j] = py
        pres_vx[j] = float(p.velocity[0])
        pres_vy[j] = float(p.velocity[1])
        pres_r[j] = p.radius
        pres_wait[j] = p.state in _WAITING_STATES
        key = (math.floor(px * inv_cell), math.floor(py * inv_cell))
        bucket = grid.get(key)
        if bucket is None:
            grid[key] = [j]
        else:
            bucket.append(j)

    acc_x = [0.0] * n_active
    acc_y = [0.0] * n_active

    for idx, ped in enumerate(active):
        px = float(ped.position[0])
        py = float(ped.position[1])
        vx = float(ped.velocity[0])
        vy = float(ped.velocity[1])
        pid = ped.agent_id
        pr = ped.radius
        is_crossing = ped.state == "crossing"

        tx, ty = _effective_target_xy(ped, geometry)
        dx_t = tx - px
        dy_t = ty - py
        dist_t = math.hypot(dx_t, dy_t)
        if dist_t > 1e-9:
            ex = dx_t / dist_t
            ey = dy_t / dist_t
            tvx = ped.desired_speed * ex
            tvy = ped.desired_speed * ey
        else:
            ex = 0.0
            ey = 0.0
            tvx = 0.0
            tvy = 0.0

        fx = (tvx - vx) / tau
        fy = (tvy - vy) / tau

        target_node = ped.current_target_node
        approaching_curb = (not is_crossing) and target_node is not None and target_node.startswith("curb_")

        # Spatial hash neighbor lookup (3x3 cells)
        if amp_soc > 0.0:
            cx_cell = math.floor(px * inv_cell)
            cy_cell = math.floor(py * inv_cell)
            for gx in (cx_cell - 1, cx_cell, cx_cell + 1):
                for gy in (cy_cell - 1, cy_cell, cy_cell + 1):
                    bucket = grid.get((gx, gy))
                    if not bucket:
                        continue
                    for j in bucket:
                        other_id = pres_id[j]
                        if other_id == pid:
                            continue
                        other_wait = pres_wait[j]
                        # Crossing pedestrians should not be shoved backward by waiting curb crowds
                        if is_crossing and other_wait:
                            continue
                        r_ij = pr + pres_r[j]
                        cutoff = r_ij + cutoff_extra
                        dx = px - pres_x[j]
                        if dx > cutoff or dx < -cutoff:
                            continue
                        dy = py - pres_y[j]
                        if dy > cutoff or dy < -cutoff:
                            continue
                        dist = math.hypot(dx, dy)
                        if dist > cutoff:
                            continue
                        if dist < 1e-6:
                            angle = ((pid * 37 + other_id * 17) % 360) * _DEG_TO_RAD
                            nx = math.cos(angle)
                            ny = math.sin(angle)
                        else:
                            inv_d = 1.0 / dist
                            nx = dx * inv_d
                            ny = dy * inv_d

                        # Soften repulsion from stationary waiting curb pedestrians so both
                        # newcomers and sidewalk passersby move past waiting clusters cleanly.
                        scale_w = 0.45 if other_wait else 1.0
                        mag = scale_w * amp_soc * math.exp((r_ij - dist) / range_soc)
                        fx += mag * nx
                        fy += mag * ny

                        # Subtle right-side passing bias during close head-on encounters on sidewalks
                        if (not other_wait) and dist < 1.35 and dist_t > 0.4:
                            other_speed = math.hypot(pres_vx[j], pres_vy[j])
                            if other_speed > 0.25 and (ex * pres_vx[j] + ey * pres_vy[j]) < -0.3 * other_speed:
                                # Lateral vector pointing to the walker's right: (ey, -ex)
                                fx += 0.28 * ped.desired_speed * ey
                                fy += -0.28 * ped.desired_speed * ex

        if not is_crossing:
            ox, oy = sidewalks.obstacle_repulsion_xy(px, py, pr, amp_obs, range_obs)
            fx += ox
            fy += oy

        norm_a = math.hypot(fx, fy)
        if norm_a > max_accel:
            s_a = max_accel / norm_a
            fx *= s_a
            fy *= s_a

        acc_x[idx] = fx
        acc_y[idx] = fy

    # Integrate velocities & clamp to valid walkable corridor
    max_speed_factor = 1.4
    half_dt = 0.5 * dt_s
    for idx, ped in enumerate(active):
        px = float(ped.position[0])
        py = float(ped.position[1])
        v_old_x = float(ped.velocity[0])
        v_old_y = float(ped.velocity[1])

        v_new_x = v_old_x + acc_x[idx] * dt_s
        v_new_y = v_old_y + acc_y[idx] * dt_s
        speed = math.hypot(v_new_x, v_new_y)
        speed_cap = max_speed_factor * ped.desired_speed
        if speed > speed_cap:
            s_v = speed_cap / speed
            v_new_x *= s_v
            v_new_y *= s_v

        pos_raw_x = px + (v_old_x + v_new_x) * half_dt
        pos_raw_y = py + (v_old_y + v_new_y) * half_dt

        if ped.state == "crossing" and ped.active_crossing_id is not None:
            pos_c_x, pos_c_y = crossings[ped.active_crossing_id].clamp_to_crossing_xy(pos_raw_x, pos_raw_y, margin=0.0)
        else:
            target_node = ped.current_target_node
            is_curb_target = target_node is not None and target_node.startswith("curb_")
            margin = 0.0 if is_curb_target else min(ped.radius * 0.5, 0.2)
            pos_c_x, pos_c_y = sidewalks.clamp_to_sidewalk_xy(pos_raw_x, pos_raw_y, radius=margin)

        corr_x = pos_c_x - pos_raw_x
        corr_y = pos_c_y - pos_raw_y
        corr_norm = math.hypot(corr_x, corr_y)
        if corr_norm > 1e-6:
            inv_cn = 1.0 / corr_norm
            n_wx = corr_x * inv_cn
            n_wy = corr_y * inv_cn
            v_into = v_new_x * n_wx + v_new_y * n_wy
            if v_into < 0.0:
                v_new_x -= v_into * n_wx
                v_new_y -= v_into * n_wy

        ped.position[0] = pos_c_x
        ped.position[1] = pos_c_y
        ped.velocity[0] = v_new_x
        ped.velocity[1] = v_new_y

    # Hard physical non-overlap between active pedestrians via spatial hash (O(N))
    active_grid: Dict[Tuple[int, int], List[int]] = {}
    sep_cell = max(0.8, 2.0 * max_r)
    inv_sep = 1.0 / sep_cell
    for i, p in enumerate(active):
        key = (math.floor(float(p.position[0]) * inv_sep), math.floor(float(p.position[1]) * inv_sep))
        b = active_grid.get(key)
        if b is None:
            active_grid[key] = [i]
        else:
            b.append(i)

    for i in range(n_active):
        pi = active[i]
        pix = float(pi.position[0])
        piy = float(pi.position[1])
        pir = pi.radius
        cx_i = math.floor(pix * inv_sep)
        cy_i = math.floor(piy * inv_sep)
        for gx in (cx_i - 1, cx_i, cx_i + 1):
            for gy in (cy_i - 1, cy_i, cy_i + 1):
                bucket = active_grid.get((gx, gy))
                if not bucket:
                    continue
                for j in bucket:
                    if j <= i:
                        continue
                    pj = active[j]
                    min_sep = 0.85 * (pir + pj.radius)
                    dx = pix - float(pj.position[0])
                    if dx >= min_sep or dx <= -min_sep:
                        continue
                    dy = piy - float(pj.position[1])
                    if dy >= min_sep or dy <= -min_sep:
                        continue
                    dist = math.hypot(dx, dy)
                    if dist < min_sep:
                        if dist > 1e-6:
                            inv_d = 1.0 / dist
                            nx = dx * inv_d
                            ny = dy * inv_d
                        else:
                            nx = 1.0
                            ny = 0.0
                        perp_x = -ny
                        perp_y = nx
                        overlap = min_sep - dist
                        shift_x = 0.5 * overlap * nx + 0.15 * overlap * perp_x
                        shift_y = 0.5 * overlap * ny + 0.15 * overlap * perp_y

                        for ped_item, sgn in ((pi, 1.0), (pj, -1.0)):
                            cx = float(ped_item.position[0]) + sgn * shift_x
                            cy = float(ped_item.position[1]) + sgn * shift_y
                            if ped_item.state == "crossing" and ped_item.active_crossing_id is not None:
                                clx, cly = crossings[ped_item.active_crossing_id].clamp_to_crossing_xy(cx, cy, margin=0.0)
                            else:
                                clx, cly = sidewalks.clamp_to_sidewalk_xy(cx, cy, radius=0.0)
                            ped_item.position[0] = clx
                            ped_item.position[1] = cly

                        pix = float(pi.position[0])
                        piy = float(pi.position[1])

                        rel_vx = float(pi.velocity[0]) - float(pj.velocity[0])
                        rel_vy = float(pi.velocity[1]) - float(pj.velocity[1])
                        closing = rel_vx * nx + rel_vy * ny
                        if closing < 0.0:
                            half_c = 0.5 * closing
                            pi.velocity[0] -= half_c * nx
                            pi.velocity[1] -= half_c * ny
                            pj.velocity[0] += half_c * nx
                            pj.velocity[1] += half_c * ny


def _evaluate_gap_cached(
    crossing: CrossingSegment,
    ped_desired_speed: float,
    ped_gap_margin_h: float,
    state: SimulationState,
    geometry: IntersectionGeometry,
    signal_state: SignalState,
    config: ThermoCityConfig,
    gap_interval_cache: Dict[str, Tuple[List[Tuple[float, float]], float | None, Tuple[int | None, ...]]],
    horizon_s: float = 30.0,
) -> GapEvaluation:
    """Evaluate gap using per-step cached vehicle occupancy predictions for the crossing."""
    cid = crossing.crossing_id
    cached = gap_interval_cache.get(cid)
    if cached is None:
        cached = predict_crossing_occupancy_intervals(
            crossing=crossing,
            vehicles_by_lane=state.vehicles_by_lane,
            lanes=geometry.lanes,
            signal_state=signal_state,
            signals_cfg=config.signals,
            idm_cfg=config.vehicle_idm,
            horizon_s=horizon_s,
        )
        gap_interval_cache[cid] = cached

    merged, ttc_proxy, sig = cached
    gap_cfg = config.gap_acceptance
    t_cross = crossing.length_m / ped_desired_speed + gap_cfg.clear_margin_s
    g_crit = t_cross + ped_gap_margin_h

    if not merged:
        available_gap = horizon_s
    elif merged[0][0] <= 1e-6:
        available_gap = 0.0
    else:
        available_gap = merged[0][0]

    feasible = available_gap >= (t_cross + gap_cfg.safe_margin_s)
    if not feasible:
        p_acc = 0.0
    else:
        exponent = -(available_gap - g_crit) / gap_cfg.logistic_scale_s
        if exponent < -60.0:
            exponent = -60.0
        elif exponent > 60.0:
            exponent = 60.0
        p_acc = 1.0 / (1.0 + math.exp(exponent))

    return GapEvaluation(
        gap_s=available_gap,
        t_cross_s=t_cross,
        critical_gap_s=g_crit,
        feasible=feasible,
        acceptance_prob=p_acc,
        ttc_proxy_s=ttc_proxy,
        gap_signature=sig,
    )


def _has_reached_waypoint(
    ped: Pedestrian,
    target_node: str,
    geometry: IntersectionGeometry,
    tol_m: float,
) -> bool:
    """Check waypoint arrival using curb-plane tolerances for crossings and waiting zones."""
    px = float(ped.position[0])
    py = float(ped.position[1])
    tx, ty = geometry.graph.nodes[target_node]

    if ped.state == "crossing" and ped.active_crossing_id is not None:
        cseg = geometry.crossings[ped.active_crossing_id]
        if cseg.axis_crossed == "NS":
            return abs(px - tx) <= 0.20
        return abs(py - ty) <= 0.20

    # Entering a crossing curb: accept arrival anywhere along the crosswalk curb band
    if target_node.startswith("curb_") and ped.waypoint_idx + 1 < len(ped.waypoints):
        next_node = ped.waypoints[ped.waypoint_idx + 1]
        edge = geometry.graph.edges.get((target_node, next_node))
        if edge is not None and edge.crossing_id is not None:
            cseg = geometry.crossings[edge.crossing_id]
            half_w = 0.5 * cseg.width_m - 0.10
            if cseg.axis_crossed == "NS":
                if abs(px - tx) <= 0.22 and abs(py - ty) <= half_w:
                    return True
            else:
                if abs(py - ty) <= 0.22 and abs(px - tx) <= half_w:
                    return True

    # Corner hub arrival: avoid advancing past corner while still behind perpendicular building wall
    if target_node.startswith("corner_") and ped.waypoint_idx + 1 < len(ped.waypoints):
        outer_sw = geometry.sidewalks.outer_sidewalk_m
        if abs(px) > outer_sw + 0.05 or abs(py) > outer_sw + 0.05:
            return False

    return math.hypot(tx - px, ty - py) <= tol_m


class LabSimulationSession:
    """Decoupled, memory-bounded microscopic simulation engine for ThermoCity Lab."""

    def __init__(
        self,
        config: ThermoCityConfig,
        seed: int | None = None,
        record_snapshots: bool = False,
        max_obs_points: int = 3600,
        max_events: int = 25000,
    ) -> None:
        self.config = config
        self.master_seed = int(config.simulation.seed if seed is None else seed)
        self.rng_streams = derive_rng_streams(self.master_seed)
        self.geometry = build_intersection_geometry(config.geometry)
        prepare_clean_route_cache(self.geometry)
        self.state = SimulationState(
            establishments=build_establishments(config.commerce),
            event_log=BoundedEventLog(max_events=max_events),
        )
        self.warnings: List[str] = []

        self.record_snapshots = record_snapshots
        self.max_obs_points = max_obs_points
        self.max_events = max_events

        self.dt_s = config.simulation.dt_s
        self.total_steps = int(round(config.simulation.total_duration_s / self.dt_s))
        self.snap_stride = max(1, int(round(config.simulation.snapshot_dt_s / self.dt_s)))
        self.obs_stride = max(1, int(round(config.simulation.observable_dt_s / self.dt_s)))
        self.econ_stride = max(1, int(round(config.simulation.economic_block_dt_s / self.dt_s)))
        self.econ_block_dt = self.econ_stride * self.dt_s
        self.econ_block_idx = 0
        self.current_step = 0

        # Rolling step timing & bounded histories for steady prolonged operation
        self.last_step_ms: float = 0.0
        self._step_ms_ema: float = 0.0
        self._obs_stride_mult: int = 1
        self.last_econ_by_store: Dict[str, Dict[str, float]] = {}

    @property
    def is_finished(self) -> bool:
        return self.current_step >= self.total_steps

    @property
    def progress_fraction(self) -> float:
        return min(1.0, self.current_step / max(1, self.total_steps))

    def update_live_config(self, updates: Dict[str, Any]) -> None:
        """Apply validated parameter changes mid-run without resetting agent positions."""
        new_cfg = safe_with_overrides(self.config, updates)
        self.config = new_cfg
        self.total_steps = int(round(new_cfg.simulation.total_duration_s / self.dt_s))

        # Sync live establishment parameters without resetting w or accumulated counters
        comm = new_cfg.commerce
        for q in QUADRANTS:
            est = self.state.establishments[q]
            est.base_service_rate_hz = comm.base_service_rate_hz
            est.base_queue_capacity = comm.base_queue_capacity
            est.revenue_per_purchase = comm.revenue_per_purchase[q]
            est.fixed_cost_per_s = comm.fixed_cost_per_s[q]
            est.proportional_cost_per_s = comm.proportional_cost_per_s[q]
            est.close_threshold_w = comm.close_threshold_w
        self.state.signal_state = evaluate_signal_state(self.state.time_s, self.config.signals)

    def _spawn_vehicles(self) -> None:
        idm_cfg = self.config.vehicle_idm
        for approach in APPROACHES:
            rate = self.config.arrivals.vehicle_rate_per_approach_hz[approach]
            arrivals = sample_poisson_arrivals(self.rng_streams.vehicle_arrivals, rate, self.dt_s)
            self.state.pending_vehicle_spawns[approach] += arrivals

            lane_id = self.geometry.approach_to_lane[approach]
            lane_vehicles = self.state.vehicles_by_lane[lane_id]

            while self.state.pending_vehicle_spawns[approach] > 0:
                if lane_vehicles:
                    trailing = min(lane_vehicles, key=lambda v: v.s)
                    if trailing.rear_s < idm_cfg.min_gap_m:
                        break
                    leader_v = trailing.v
                    gap_at_entry = trailing.rear_s
                else:
                    leader_v = idm_cfg.desired_speed_max_mps
                    gap_at_entry = 1e6

                v0 = sample_truncated_normal_fast(
                    self.rng_streams.agent_heterogeneity,
                    idm_cfg.desired_speed_mean_mps,
                    idm_cfg.desired_speed_std_mps,
                    idm_cfg.desired_speed_min_mps,
                    idm_cfg.desired_speed_max_mps,
                )
                init_v = min(v0, leader_v) if gap_at_entry < 20.0 else v0
                veh = Vehicle(
                    agent_id=self.state.allocate_agent_id(),
                    approach=approach,
                    lane_id=lane_id,
                    s=0.0,
                    v=init_v,
                    accel=0.0,
                    desired_speed=v0,
                    length_m=idm_cfg.length_m,
                    entry_time=self.state.time_s,
                    state="driving",
                )
                lane_vehicles.append(veh)
                self.state.pending_vehicle_spawns[approach] -= 1
                self.state.accounting.vehicles_entered += 1
                self._record_event(
                    "vehicle_entered",
                    agent_id=veh.agent_id,
                    agent_type="vehicle",
                    approach=approach,
                    lane_id=lane_id,
                )

    def _spawn_pedestrians(self) -> None:
        ped_cfg = self.config.pedestrian_social
        gap_cfg = self.config.gap_acceptance

        for portal_id in QUADRANTS:
            rate = self.config.arrivals.pedestrian_rate_per_portal_hz[portal_id]
            count = sample_poisson_arrivals(self.rng_streams.pedestrian_arrivals, rate, self.dt_s)
            portal = self.geometry.sidewalks.portals[portal_id]
            for _ in range(count):
                v0 = sample_truncated_normal_fast(
                    self.rng_streams.agent_heterogeneity,
                    ped_cfg.desired_speed_mean_mps,
                    ped_cfg.desired_speed_std_mps,
                    ped_cfg.desired_speed_min_mps,
                    ped_cfg.desired_speed_max_mps,
                )
                h_i = sample_truncated_normal_fast(
                    self.rng_streams.agent_heterogeneity,
                    gap_cfg.gap_margin_mean_s,
                    gap_cfg.gap_margin_std_s,
                    gap_cfg.gap_margin_min_s,
                    gap_cfg.gap_margin_max_s,
                )
                aid = self.state.allocate_agent_id()
                chosen_dest, chosen_route, _ = choose_destination_and_route(
                    portal_id=portal_id,
                    ped_v0=v0,
                    ped_h=h_i,
                    establishments=self.state.establishments,
                    geometry=self.geometry,
                    config=self.config,
                    rng=self.rng_streams.destination_choice,
                )

                if chosen_dest is None or chosen_route is None:
                    self.state.no_open_alternative_exits += 1
                    route_nodes = _no_purchase_exit_route(portal_id)
                    init_state = "exiting"
                    route_id = "no_purchase_exit"
                    self._record_event(
                        "no_open_alternative",
                        agent_id=aid,
                        agent_type="pedestrian",
                        portal_id=portal_id,
                    )
                else:
                    est = self.state.establishments[chosen_dest]
                    est.destinations_chosen += 1
                    est.block_choices += 1
                    route_nodes = list(chosen_route.waypoints)
                    init_state = "walking"
                    route_id = chosen_route.route_id
                    self._record_event(
                        "destination_chosen",
                        agent_id=aid,
                        agent_type="pedestrian",
                        portal_id=portal_id,
                        establishment_id=chosen_dest,
                        route_id=route_id,
                        total_cost_s=chosen_route.total_cost_s,
                    )

                init_pos = np.array(portal.position, dtype=float)
                next_x, next_y = self.geometry.graph.nodes[route_nodes[1]]
                dx = next_x - float(init_pos[0])
                dy = next_y - float(init_pos[1])
                norm_d = math.hypot(dx, dy)
                init_vel = (
                    np.array([v0 * dx / norm_d, v0 * dy / norm_d], dtype=float)
                    if norm_d > 1e-9
                    else np.zeros(2, dtype=float)
                )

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
                    entry_time=self.state.time_s,
                )
                self.state.pedestrians.append(ped)
                self.state.pedestrians_by_id[aid] = ped
                self.state.accounting.pedestrians_entered += 1
                self._record_event(
                    "pedestrian_entered",
                    agent_id=ped.agent_id,
                    agent_type="pedestrian",
                    portal_id=portal_id,
                )

    def _record_event(
        self,
        event_type: str,
        agent_id: int | None = None,
        agent_type: str | None = None,
        **details: Any,
    ) -> None:
        self.state.event_log.record(
            self.state.time_s,
            event_type,
            agent_id=agent_id,
            agent_type=agent_type,
            **details,
        )

    def _update_vehicle_crossing_occupancy(self) -> None:
        for cid, crossing in self.geometry.crossings.items():
            active_set = self.state.veh_in_crossing.setdefault(cid, set())
            now_inside: set[int] = set()
            for lane_id in crossing.lanes_crossed:
                c_start, c_end = crossing.lane_conflict_s[lane_id]
                for veh in self.state.vehicles_by_lane[lane_id]:
                    if veh.s >= c_start and veh.rear_s <= c_end:
                        now_inside.add(veh.agent_id)
                        if veh.agent_id not in active_set and cid in self.state.last_ped_exit_crossing:
                            pet = self.state.time_s - self.state.last_ped_exit_crossing[cid]
                            self.state.crossing_stats.pet_proxies_s.append(pet)
                            self._record_event(
                                "conflict_pet",
                                agent_id=veh.agent_id,
                                agent_type="vehicle",
                                crossing_id=cid,
                                follower="vehicle",
                                pet_proxy_s=pet,
                            )
            if active_set - now_inside:
                self.state.last_veh_exit_crossing[cid] = self.state.time_s
            self.state.veh_in_crossing[cid] = now_inside

    def _remove_exited_vehicles(self) -> None:
        for lane_id, vehicles in self.state.vehicles_by_lane.items():
            lane = self.geometry.lanes[lane_id]
            kept: List[Vehicle] = []
            for veh in vehicles:
                if veh.s >= lane.length_m:
                    veh.state = "exited"
                    veh.exit_time = self.state.time_s
                    self.state.accounting.vehicles_exited += 1
                    self._record_event(
                        "vehicle_exited",
                        agent_id=veh.agent_id,
                        agent_type="vehicle",
                        lane_id=lane_id,
                    )
                else:
                    kept.append(veh)
            self.state.vehicles_by_lane[lane_id] = kept

    def _try_start_crossing(
        self,
        ped: Pedestrian,
        crossing_id: str,
        signal_state: SignalState,
        gap_cache: Dict[str, Tuple[List[Tuple[float, float]], float | None, Tuple[int | None, ...]]],
    ) -> None:
        crossing = self.geometry.crossings[crossing_id]
        gap_cfg = self.config.gap_acceptance

        if crossing.kind == "signalized":
            t_needed = crossing.length_m / ped.desired_speed + gap_cfg.clear_margin_s
            if signal_state.pedestrian_green and signal_state.pedestrian_total_clear_window_s >= t_needed:
                wait_s = max(0.0, self.state.time_s - (ped.wait_start_time or self.state.time_s))
                ped.total_wait_time_s += wait_s
                self.state.crossing_stats.pedestrian_wait_times_s.append(wait_s)
                self.state.crossing_stats.signalized_crossings += 1
                if crossing_id in self.state.last_veh_exit_crossing:
                    pet = self.state.time_s - self.state.last_veh_exit_crossing[crossing_id]
                    self.state.crossing_stats.pet_proxies_s.append(pet)
                    self._record_event(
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
                ped.crossing_start_time = self.state.time_s
                # Ensure exact crossing entry position lies cleanly inside crossing corridor
                cx, cy = crossing.clamp_to_crossing_xy(float(ped.position[0]), float(ped.position[1]), margin=0.0)
                ped.position[0] = cx
                ped.position[1] = cy
                self._record_event(
                    "crossing_started",
                    agent_id=ped.agent_id,
                    agent_type="pedestrian",
                    crossing_id=crossing_id,
                    kind="signalized",
                    wait_time_s=wait_s,
                )
            return

        eval_res = _evaluate_gap_cached(
            crossing=crossing,
            ped_desired_speed=ped.desired_speed,
            ped_gap_margin_h=ped.gap_margin_h,
            state=self.state,
            geometry=self.geometry,
            signal_state=signal_state,
            config=self.config,
            gap_interval_cache=gap_cache,
        )

        has_approaching = any(x is not None for x in eval_res.gap_signature)
        if eval_res.gap_s <= 0.0:
            ped.last_gap_signature = None
            return

        if has_approaching and ped.last_gap_signature == eval_res.gap_signature:
            return

        self.state.crossing_stats.gaps_offered += 1
        self._record_event(
            "gap_offered",
            agent_id=ped.agent_id,
            agent_type="pedestrian",
            crossing_id=crossing_id,
            gap_s=eval_res.gap_s,
            feasible=eval_res.feasible,
            critical_gap_s=eval_res.critical_gap_s,
        )

        if not eval_res.feasible:
            self.state.crossing_stats.gaps_infeasible += 1
            self.state.crossing_stats.gaps_rejected += 1
            if has_approaching:
                ped.last_gap_signature = eval_res.gap_signature
            self._record_event(
                "gap_rejected",
                agent_id=ped.agent_id,
                agent_type="pedestrian",
                crossing_id=crossing_id,
                gap_s=eval_res.gap_s,
                reason="infeasible",
            )
            return

        u = float(self.rng_streams.gap_acceptance.uniform(0.0, 1.0))
        if u < eval_res.acceptance_prob:
            self.state.crossing_stats.gaps_accepted += 1
            wait_s = max(0.0, self.state.time_s - (ped.wait_start_time or self.state.time_s))
            ped.total_wait_time_s += wait_s
            self.state.crossing_stats.pedestrian_wait_times_s.append(wait_s)
            self.state.crossing_stats.unsignalized_crossings += 1
            if eval_res.ttc_proxy_s is not None:
                self.state.crossing_stats.ttc_proxies_s.append(eval_res.ttc_proxy_s)
            if crossing_id in self.state.last_veh_exit_crossing:
                pet = self.state.time_s - self.state.last_veh_exit_crossing[crossing_id]
                self.state.crossing_stats.pet_proxies_s.append(pet)
                self._record_event(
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
            ped.crossing_start_time = self.state.time_s
            ped.last_gap_signature = None
            cx, cy = crossing.clamp_to_crossing_xy(float(ped.position[0]), float(ped.position[1]), margin=0.0)
            ped.position[0] = cx
            ped.position[1] = cy
            self._record_event(
                "gap_accepted",
                agent_id=ped.agent_id,
                agent_type="pedestrian",
                crossing_id=crossing_id,
                gap_s=eval_res.gap_s,
                acceptance_prob=eval_res.acceptance_prob,
                ttc_proxy_s=eval_res.ttc_proxy_s,
            )
            self._record_event(
                "crossing_started",
                agent_id=ped.agent_id,
                agent_type="pedestrian",
                crossing_id=crossing_id,
                kind="unsignalized",
                wait_time_s=wait_s,
                ttc_proxy_s=eval_res.ttc_proxy_s,
            )
        else:
            self.state.crossing_stats.gaps_rejected += 1
            if has_approaching:
                ped.last_gap_signature = eval_res.gap_signature
            self._record_event(
                "gap_rejected",
                agent_id=ped.agent_id,
                agent_type="pedestrian",
                crossing_id=crossing_id,
                gap_s=eval_res.gap_s,
                acceptance_prob=eval_res.acceptance_prob,
                reason="probabilistic",
            )

    def _process_pedestrian_decisions_and_waypoints(self, signal_state: SignalState) -> None:
        tol_m = self.config.pedestrian_social.waypoint_tolerance_m
        remaining: List[Pedestrian] = []
        gap_cache: Dict[str, Tuple[List[Tuple[float, float]], float | None, Tuple[int | None, ...]]] = {}

        for ped in self.state.pedestrians:
            if ped.state in ("in_queue", "in_service"):
                remaining.append(ped)
                continue

            if ped.state in ("waiting_signal", "waiting_gap"):
                assert ped.active_crossing_id is not None
                self._try_start_crossing(ped, ped.active_crossing_id, signal_state, gap_cache)
                remaining.append(ped)
                continue

            target = ped.current_target_node
            if target is None:
                ped.state = "exited"
                ped.exit_time = self.state.time_s
                self.state.accounting.pedestrians_exited += 1
                self.state.pedestrians_by_id.pop(ped.agent_id, None)
                self._record_event(
                    "pedestrian_exited",
                    agent_id=ped.agent_id,
                    agent_type="pedestrian",
                    portal_id=ped.portal_id,
                )
                continue

            if _has_reached_waypoint(ped, target, self.geometry, tol_m):
                if ped.state == "crossing" and ped.active_crossing_id is not None:
                    cid = ped.active_crossing_id
                    cross_dur = max(0.0, self.state.time_s - (ped.crossing_start_time or self.state.time_s))
                    self.state.crossing_stats.pedestrian_crossing_times_s.append(cross_dur)
                    self.state.last_ped_exit_crossing[cid] = self.state.time_s
                    self._record_event(
                        "crossing_completed",
                        agent_id=ped.agent_id,
                        agent_type="pedestrian",
                        crossing_id=cid,
                        crossing_duration_s=cross_dur,
                    )
                    ped.active_crossing_id = None
                    ped.crossing_start_time = None
                    ped.state = "walking" if ped.destination_id is not None else "exiting"
                    sx, sy = self.geometry.sidewalks.clamp_to_sidewalk_xy(float(ped.position[0]), float(ped.position[1]), radius=0.0)
                    ped.position[0] = sx
                    ped.position[1] = sy

                if ped.waypoint_idx >= len(ped.waypoints) - 1:
                    if ped.destination_id is not None:
                        dest_id = ped.destination_id
                        est = self.state.establishments[dest_id]
                        handle_store_arrival(
                            ped=ped,
                            est=est,
                            time_s=self.state.time_s,
                            rng_service=self.rng_streams.commerce_service,
                            event_log=self.state.event_log,
                            on_exit=lambda p, q=dest_id: _assign_pedestrian_exit(p, q, self.geometry),
                        )
                        remaining.append(ped)
                        continue

                    ped.waypoint_idx += 1
                    ped.state = "exited"
                    ped.exit_time = self.state.time_s
                    self.state.accounting.pedestrians_exited += 1
                    self.state.pedestrians_by_id.pop(ped.agent_id, None)
                    self._record_event(
                        "pedestrian_exited",
                        agent_id=ped.agent_id,
                        agent_type="pedestrian",
                        portal_id=ped.portal_id,
                    )
                    continue

                curr_node = ped.waypoints[ped.waypoint_idx]
                next_node = ped.waypoints[ped.waypoint_idx + 1]
                edge = self.geometry.graph.edges[(curr_node, next_node)]

                if edge.crossing_id is not None:
                    sx, sy = self.geometry.sidewalks.clamp_to_sidewalk_xy(
                        float(ped.position[0]), float(ped.position[1]), radius=0.0
                    )
                    ped.position[0] = sx
                    ped.position[1] = sy
                    ped.velocity[0] = 0.0
                    ped.velocity[1] = 0.0
                    ped.active_crossing_id = edge.crossing_id
                    ped.wait_start_time = self.state.time_s
                    ped.last_gap_signature = None
                    ped.state = "waiting_signal" if edge.kind == "signalized_crossing" else "waiting_gap"
                    self._try_start_crossing(ped, edge.crossing_id, signal_state, gap_cache)
                else:
                    ped.waypoint_idx += 1

            remaining.append(ped)

        self.state.pedestrians = remaining

    def _record_observable_sample(self, signal_state: SignalState, flow_window_s: float = 60.0) -> None:
        t = self.state.time_s
        t_cutoff = t - flow_window_s
        eff_win = min(max(t, 1e-6), flow_window_s)
        section_flows: Dict[str, float] = {}
        for lane_id, q in self.state.section_passage_times.items():
            while q and q[0] <= t_cutoff:
                q.popleft()
            section_flows[lane_id] = len(q) / eff_win if t > 0.0 else 0.0

        lane_densities = compute_lane_densities(self.state.vehicles_by_lane, self.geometry.lanes)
        lane_queues = compute_lane_queue_lengths(self.state.vehicles_by_lane, self.geometry.lanes)
        mean_v_speed = compute_mean_vehicle_speed(self.state.vehicles_by_lane)

        waits = self.state.crossing_stats.pedestrian_wait_times_s
        mean_wait = float(sum(waits) / len(waits)) if waits else float("nan")

        ped_waiting = sum(1 for p in self.state.pedestrians if p.state in _WAITING_STATES)
        ped_crossing = sum(1 for p in self.state.pedestrians if p.state == "crossing")

        dist_metrics = compute_distribution_metrics(
            {eid: float(est.purchases_completed) for eid, est in self.state.establishments.items()}
        )

        row: Dict[str, Any] = {
            "time_s": round(t, 6),
            "signal_phase": signal_state.phase_name,
            "vehicles_present": self.state.total_vehicles_present,
            "pedestrians_present": self.state.total_pedestrians_present,
            "pedestrians_waiting": ped_waiting,
            "pedestrians_crossing": ped_crossing,
            "mean_veh_speed_mps": float("nan") if mean_v_speed is None else mean_v_speed,
            "sig_crossings_cum": self.state.crossing_stats.signalized_crossings,
            "unsig_crossings_cum": self.state.crossing_stats.unsignalized_crossings,
            "gaps_offered_cum": self.state.crossing_stats.gaps_offered,
            "gaps_accepted_cum": self.state.crossing_stats.gaps_accepted,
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
            est = self.state.establishments[eid]
            row[f"{eid}_w"] = est.w
            row[f"{eid}_choices"] = est.destinations_chosen
            row[f"{eid}_arrivals"] = est.physical_arrivals
            row[f"{eid}_queue_entries"] = est.queue_entries
            row[f"{eid}_current_occupancy"] = est.current_occupancy
            row[f"{eid}_purchases"] = est.purchases_completed
            row[f"{eid}_lost_demand"] = est.lost_demand

        self.state.observable_series.append(row)
        # Keep memory bounded in prolonged interactive simulations while retaining full time span
        if self.max_obs_points and len(self.state.observable_series) > self.max_obs_points:
            self.state.observable_series = self.state.observable_series[::2]
            self._obs_stride_mult *= 2

    def _capture_snapshot(self, signal_state: SignalState) -> Dict[str, Any]:
        veh_records = []
        for lane_id, vehs in self.state.vehicles_by_lane.items():
            lane = self.geometry.lanes[lane_id]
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
            for p in self.state.pedestrians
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
            for eid, est in self.state.establishments.items()
        }
        return {
            "time_s": round(self.state.time_s, 6),
            "signal_phase": signal_state.phase_name,
            "lane_green": dict(signal_state.lane_green),
            "pedestrian_green": signal_state.pedestrian_green,
            "vehicles": veh_records,
            "pedestrians": ped_records,
            "establishments": est_records,
        }

    def step_one(self) -> None:
        """Advance exactly one microscopic step dt_s in the deterministic 8-step order."""
        if self.is_finished:
            return

        t0 = time.perf_counter()
        step = self.current_step
        self.state.step_idx = step
        self.state.time_s = step * self.dt_s

        # 1. Update traffic signals
        signal_state = evaluate_signal_state(self.state.time_s, self.config.signals)
        self.state.signal_state = signal_state

        # 2. Stochastic open-boundary arrivals
        self._spawn_vehicles()
        self._spawn_pedestrians()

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
            for veh in lane_vehicles:
                s_old = pre_s.get(veh.agent_id, veh.s)
                if s_old <= lane.stop_line_s < veh.s:
                    self.state.section_passage_times[lane_id].append(self.state.time_s)

        self._update_vehicle_crossing_occupancy()
        self._remove_exited_vehicles()

        # 4. Pedestrian decisions, crossing initiation, and O(N) social force movement
        self._process_pedestrian_decisions_and_waypoints(signal_state)
        step_pedestrians_social_force_fast(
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

        # 6-7. Record observables (and optional snapshots)
        effective_obs_stride = self.obs_stride * self._obs_stride_mult
        if step % effective_obs_stride == 0:
            self._record_observable_sample(signal_state)
        if self.record_snapshots and step % self.snap_stride == 0:
            self.state.snapshots.append(self._capture_snapshot(signal_state))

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
            for rec in block_records:
                self.last_econ_by_store[rec.establishment_id] = {
                    "net_profit_rate": rec.net_profit_rate,
                    "productivity_pi": rec.productivity_pi,
                    "revenue_rate": rec.revenue_rate,
                    "operating_cost_rate": rec.operating_cost_rate,
                    "purchase_rate_q_hz": rec.purchase_rate_q_hz,
                }

        self.current_step += 1
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.last_step_ms = elapsed_ms
        self._step_ms_ema = elapsed_ms if self._step_ms_ema == 0.0 else (0.9 * self._step_ms_ema + 0.1 * elapsed_ms)

    def step_for(self, duration_s: float) -> int:
        steps_req = max(1, int(round(duration_s / self.dt_s)))
        done = 0
        while done < steps_req and not self.is_finished:
            self.step_one()
            done += 1
        return done

    def build_live_frame(self) -> Dict[str, Any]:
        """Serialize compact, minimal frame state for 60 FPS Canvas 2D rendering."""
        sig = evaluate_signal_state(self.state.time_s, self.config.signals)
        self.state.signal_state = sig

        vehicles_out = []
        for lane_id, vehs in self.state.vehicles_by_lane.items():
            lane = self.geometry.lanes[lane_id]
            dx, dy = lane.direction
            sx0, sy0 = lane.start_pos
            for v in vehs:
                vehicles_out.append({
                    "id": v.agent_id,
                    "l": lane_id,
                    "x": round(sx0 + dx * v.s, 3),
                    "y": round(sy0 + dy * v.s, 3),
                    "vx": round(dx * v.v, 3),
                    "vy": round(dy * v.v, 3),
                    "v": round(v.v, 2),
                    "a": round(v.accel, 2),
                    "len": v.length_m,
                    "st": v.state,
                })

        peds_out = []
        ped_crossing = 0
        ped_waiting = 0
        ped_in_queue = 0
        for p in self.state.pedestrians:
            st = p.state
            if st == "crossing":
                ped_crossing += 1
            elif st in _WAITING_STATES:
                ped_waiting += 1
            elif st in ("in_queue", "in_service"):
                ped_in_queue += 1
                continue  # Rendered in store queue bay instead of overlapping at one point
            vx = float(p.velocity[0])
            vy = float(p.velocity[1])
            peds_out.append({
                "id": p.agent_id,
                "x": round(float(p.position[0]), 3),
                "y": round(float(p.position[1]), 3),
                "vx": round(vx, 3),
                "vy": round(vy, 3),
                "v": round(math.hypot(vx, vy), 2),
                "st": st,
                "d": p.destination_id,
                "c": p.active_crossing_id,
            })

        lane_queues = compute_lane_queue_lengths(self.state.vehicles_by_lane, self.geometry.lanes)
        mean_v_speed = compute_mean_vehicle_speed(self.state.vehicles_by_lane)
        waits = self.state.crossing_stats.pedestrian_wait_times_s
        mean_wait = float(sum(waits) / len(waits)) if waits else None

        est_out = {}
        store_occ_total = 0
        total_purchases = 0
        total_lost = 0
        for eid in QUADRANTS:
            est = self.state.establishments[eid]
            occ = est.current_occupancy
            store_occ_total += occ
            total_purchases += est.purchases_completed
            total_lost += est.lost_demand
            last_ec = self.last_econ_by_store.get(eid, {})
            est_out[eid] = {
                "w": round(est.w, 4),
                "area": round(est.physical_area_m2, 1),
                "open": est.is_open,
                "occ": occ,
                "wait": est.current_waiting_count,
                "cap": est.capacity_k,
                "mu": round(est.service_rate_mu, 4),
                "choices": est.destinations_chosen,
                "arrivals": est.physical_arrivals,
                "q_entries": est.queue_entries,
                "purchases": est.purchases_completed,
                "lost": est.lost_demand,
                "profit": round(last_ec.get("net_profit_rate", 0.0), 4),
                "prod": round(last_ec.get("productivity_pi", 0.0), 6),
            }

        dist = compute_distribution_metrics(
            {eid: float(self.state.establishments[eid].purchases_completed) for eid in QUADRANTS}
        )

        return {
            "time_s": round(self.state.time_s, 3),
            "total_duration_s": self.config.simulation.total_duration_s,
            "step_idx": self.current_step,
            "is_finished": self.is_finished,
            "progress": round(self.progress_fraction, 4),
            "unsig_enabled": bool(self.config.gap_acceptance.enable_unsignalized_crossings),
            "signal": {
                "phase": sig.phase_name,
                "rem_s": round(sig.time_remaining_in_phase_s, 1),
                "cycle_t": round(sig.cycle_time_s, 1),
                "cycle_dur": round(self.config.signals.cycle_duration_s, 1),
                "lane_green": dict(sig.lane_green),
                "ped_green": sig.pedestrian_green,
            },
            "vehicles": vehicles_out,
            "pedestrians": peds_out,
            "establishments": est_out,
            "kpis": {
                "veh_present": self.state.total_vehicles_present,
                "veh_entered": self.state.accounting.vehicles_entered,
                "veh_exited": self.state.accounting.vehicles_exited,
                "ped_present": self.state.total_pedestrians_present,
                "ped_entered": self.state.accounting.pedestrians_entered,
                "ped_exited": self.state.accounting.pedestrians_exited,
                "ped_crossing": ped_crossing,
                "ped_waiting": ped_waiting,
                "ped_in_queue": ped_in_queue,
                "veh_queue_total": sum(lane_queues.values()),
                "veh_queues": lane_queues,
                "store_occ_total": store_occ_total,
                "purchases": total_purchases,
                "lost_demand": total_lost,
                "sig_crossings": self.state.crossing_stats.signalized_crossings,
                "unsig_crossings": self.state.crossing_stats.unsignalized_crossings,
                "gaps_offered": self.state.crossing_stats.gaps_offered,
                "gaps_accepted": self.state.crossing_stats.gaps_accepted,
                "mean_ped_wait_s": round(mean_wait, 2) if mean_wait is not None else None,
                "mean_veh_speed_mps": round(mean_v_speed, 2) if mean_v_speed is not None else None,
                "entropy_norm": round(dist.normalized_entropy, 4) if dist.normalized_entropy is not None else None,
                "herfindahl": round(dist.herfindahl_index, 4) if dist.herfindahl_index is not None else None,
                "symmetry_m": round(dist.symmetry_order_m, 4) if dist.symmetry_order_m is not None else None,
                "shares": dist.shares,
                "dominant": dist.dominant_store,
                "no_open_exits": self.state.no_open_alternative_exits,
            },
            "perf": {
                "step_ms": round(self.last_step_ms, 3),
                "avg_step_ms": round(self._step_ms_ema, 3),
            },
        }

    def build_geometry_payload(self) -> Dict[str, Any]:
        """Serialize static intersection geometry once at connection / reset."""
        cfg = self.config.geometry
        lanes_out = {}
        for lid, lane in self.geometry.lanes.items():
            lanes_out[lid] = {
                "id": lid,
                "approach": lane.approach,
                "axis": lane.axis,
                "dir": list(lane.direction),
                "start": list(lane.start_pos),
                "end": list(lane.end_pos),
                "width": lane.width_m,
                "stop_line_s": lane.stop_line_s,
            }
        crossings_out = {}
        for cid, cseg in self.geometry.crossings.items():
            crossings_out[cid] = {
                "id": cid,
                "kind": cseg.kind,
                "axis": cseg.axis_crossed,
                "a": list(cseg.pos_a),
                "b": list(cseg.pos_b),
                "width": cseg.width_m,
                "len": cseg.length_m,
            }
        stores_out = {
            q: {
                "id": q,
                "entrance": list(site.entrance_pos),
            }
            for q, site in self.geometry.sidewalks.establishments.items()
        }
        portals_out = {
            q: {
                "id": q,
                "pos": list(site.position),
            }
            for q, site in self.geometry.sidewalks.portals.items()
        }
        return {
            "arm_length_m": cfg.arm_length_m,
            "road_half_width_m": cfg.road_half_width_m,
            "lane_width_m": cfg.lane_width_m,
            "sidewalk_width_m": cfg.sidewalk_width_m,
            "outer_sidewalk_m": self.geometry.sidewalks.outer_sidewalk_m,
            "crosswalk_width_m": cfg.crosswalk_width_m,
            "stop_line_offset_m": cfg.stop_line_offset_m,
            "midblock_offset_m": cfg.midblock_crossing_offset_m,
            "unsig_enabled": bool(self.config.gap_acceptance.enable_unsignalized_crossings),
            "lanes": lanes_out,
            "crossings": crossings_out,
            "stores": stores_out,
            "portals": portals_out,
        }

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


def run_lab_simulation(
    config: ThermoCityConfig,
    seed: int | None = None,
    record_snapshots: bool = False,
) -> SimulationResult:
    """Run a deterministic ThermoCity Lab simulation from t=0 to total_duration_s."""
    session = LabSimulationSession(config=config, seed=seed, record_snapshots=record_snapshots)
    session.step_for(config.simulation.total_duration_s)
    return session.build_result()


def compute_live_spatial_density(
    session: LabSimulationSession,
    species: str = "pedestrians",
) -> Dict[str, Any]:
    """Compute spatial kernel density & flux field directly from live session state."""
    if species == "vehicles":
        agents = []
        for lane_id, vehs in session.state.vehicles_by_lane.items():
            lane = session.geometry.lanes[lane_id]
            for v in vehs:
                pos = lane.position_at(v.s)
                vel = lane.velocity_vector(v.v)
                agents.append({"x": float(pos[0]), "y": float(pos[1]), "vx": float(vel[0]), "vy": float(vel[1])})
    else:
        agents = [
            {"x": float(p.position[0]), "y": float(p.position[1]), "vx": float(p.velocity[0]), "vy": float(p.velocity[1])}
            for p in session.state.pedestrians
        ]
    field_res = compute_spatial_fields(
        agents=agents,
        species=species,
        time_s=session.state.time_s,
        domain_min_m=session.geometry.domain_min,
        domain_max_m=session.geometry.domain_max,
        resolution_m=session.config.geometry.spatial_resolution_m,
        kernel_width_m=session.config.geometry.kernel_width_m,
    )
    return {
        "species": species,
        "time_s": round(session.state.time_s, 2),
        "domain_min": field_res.domain_min_m,
        "domain_max": field_res.domain_max_m,
        "resolution_m": field_res.resolution_m,
        "kernel_width_m": field_res.kernel_width_m,
        "integrated_count": round(field_res.integrated_agent_count, 3),
        "max_density": float(np.max(field_res.density)),
        "density": np.round(field_res.density, 5).tolist(),
    }
