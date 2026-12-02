"""Simplified social force pedestrian dynamics over the embedded sidewalk/crossing network."""

from __future__ import annotations

import math
from typing import Dict, List

from thermocity.agents.pedestrian import Pedestrian
from thermocity.config import PedestrianSocialConfig
from thermocity.geometry.crossings import CrossingSegment
from thermocity.geometry.intersection import IntersectionGeometry

_DEG_TO_RAD = math.pi / 180.0
_NON_PRESENT_STATES = frozenset({"in_queue", "in_service", "exited", "lost_demand"})
_MOVING_STATES = frozenset({"walking", "crossing", "exiting"})


def step_pedestrians_social_force(
    pedestrians: List[Pedestrian],
    geometry: IntersectionGeometry,
    cfg: PedestrianSocialConfig,
    dt_s: float,
) -> None:
    """Update positions and velocities of moving pedestrians using the social force model.

    Uses scalar float arithmetic with bounding-box spatial pruning to avoid per-pair
    NumPy array allocations while preserving exact physical trajectories.
    """
    active = [p for p in pedestrians if p.state in _MOVING_STATES]
    if not active:
        return

    present = [p for p in pedestrians if p.state not in _NON_PRESENT_STATES]

    graph_nodes = geometry.graph.nodes
    sidewalks = geometry.sidewalks
    crossings: Dict[str, CrossingSegment] = geometry.crossings

    amp_soc = cfg.repulsion_amplitude_mps2
    range_soc = cfg.repulsion_range_m
    cutoff_extra = 5.0 * range_soc
    tau = cfg.relaxation_time_s
    max_accel = cfg.max_accel_mps2
    amp_obs = cfg.obstacle_repulsion_amplitude_mps2
    range_obs = cfg.obstacle_repulsion_range_m

    # Pre-extract scalar coordinates for all present pedestrians
    n_present = len(present)
    pres_ids = [p.agent_id for p in present]
    pres_x = [float(p.position[0]) for p in present]
    pres_y = [float(p.position[1]) for p in present]
    pres_r = [p.radius for p in present]

    n_active = len(active)
    acc_x = [0.0] * n_active
    acc_y = [0.0] * n_active

    for idx, ped in enumerate(active):
        px = float(ped.position[0])
        py = float(ped.position[1])
        vx = float(ped.velocity[0])
        vy = float(ped.velocity[1])
        pid = ped.agent_id
        pr = ped.radius

        target_node = ped.current_target_node
        if target_node is None:
            tvx = 0.0
            tvy = 0.0
        else:
            tx, ty = graph_nodes[target_node]
            dx_t = tx - px
            dy_t = ty - py
            dist_t = math.hypot(dx_t, dy_t)
            if dist_t > 1e-9:
                scale = ped.desired_speed / dist_t
                tvx = dx_t * scale
                tvy = dy_t * scale
            else:
                tvx = 0.0
                tvy = 0.0

        # 1. Relaxation toward desired velocity
        fx = (tvx - vx) / tau
        fy = (tvy - vy) / tau

        # 2. Pedestrian-pedestrian repulsion with fast AABB filter
        if amp_soc > 0.0:
            for j in range(n_present):
                other_id = pres_ids[j]
                if other_id == pid:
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
                mag = amp_soc * math.exp((r_ij - dist) / range_soc)
                fx += mag * nx
                fy += mag * ny

        # 3. Obstacle/border repulsion (only on sidewalks, not mid-crosswalk)
        if ped.state != "crossing":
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

    # Integrate and enforce hard geometric bounds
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

    # Enforce hard physical non-overlap between active pedestrians
    for i in range(n_active):
        pi = active[i]
        pix = float(pi.position[0])
        piy = float(pi.position[1])
        pir = pi.radius
        for j in range(i + 1, n_active):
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

                for ped, sgn in ((pi, 1.0), (pj, -1.0)):
                    cx = float(ped.position[0]) + sgn * shift_x
                    cy = float(ped.position[1]) + sgn * shift_y
                    if ped.state == "crossing" and ped.active_crossing_id is not None:
                        clx, cly = crossings[ped.active_crossing_id].clamp_to_crossing_xy(cx, cy, margin=0.0)
                    else:
                        clx, cly = sidewalks.clamp_to_sidewalk_xy(cx, cy, radius=0.0)
                    ped.position[0] = clx
                    ped.position[1] = cly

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
