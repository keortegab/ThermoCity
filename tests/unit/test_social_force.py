"""Verification tests for social force pedestrian dynamics and geometric constraints."""

import numpy as np

from thermocity.agents.pedestrian import Pedestrian
from thermocity.config import load_config
from thermocity.dynamics.social_force import step_pedestrians_social_force
from thermocity.geometry import build_intersection_geometry


def test_isolated_pedestrian_walks_at_desired_speed():
    cfg = load_config()
    geom = build_intersection_geometry(cfg.geometry)
    ped = Pedestrian(
        agent_id=1,
        portal_id="NW",
        position=np.array([-4.25, 60.0], dtype=float),
        velocity=np.array([0.0, 0.0], dtype=float),
        desired_speed=1.35,
        gap_margin_h=1.0,
        radius=cfg.pedestrian_social.personal_radius_m,
        waypoints=["portal_NW", "mid_N_W"],
        waypoint_idx=1,
        state="walking",
    )

    dt = 0.05
    for _ in range(int(10.0 / dt)):
        step_pedestrians_social_force([ped], geom, cfg.pedestrian_social, dt)

    assert np.isclose(ped.speed, 1.35, atol=0.05)
    assert ped.velocity[1] < 0.0
    assert geom.sidewalks.is_on_sidewalk(ped.position)


def test_pedestrian_repulsion_separates_approaching_agents_and_respects_sidewalk():
    cfg = load_config()
    geom = build_intersection_geometry(cfg.geometry)
    p1 = Pedestrian(
        agent_id=1,
        portal_id="NW",
        position=np.array([-4.25, 40.0], dtype=float),
        velocity=np.array([0.0, -1.3], dtype=float),
        desired_speed=1.3,
        gap_margin_h=1.0,
        radius=cfg.pedestrian_social.personal_radius_m,
        waypoints=["portal_NW", "mid_N_W"],
        waypoint_idx=1,
        state="walking",
    )
    p2 = Pedestrian(
        agent_id=2,
        portal_id="NW",
        position=np.array([-4.25, 38.0], dtype=float),
        velocity=np.array([0.0, 1.3], dtype=float),
        desired_speed=1.3,
        gap_margin_h=1.0,
        radius=cfg.pedestrian_social.personal_radius_m,
        waypoints=["mid_N_W", "portal_NW"],
        waypoint_idx=1,
        state="walking",
    )

    dt = 0.05
    min_dist = float("inf")
    for _ in range(int(5.0 / dt)):
        step_pedestrians_social_force([p1, p2], geom, cfg.pedestrian_social, dt)
        dist = float(np.linalg.norm(p1.position - p2.position))
        min_dist = min(min_dist, dist)
        assert geom.sidewalks.is_on_sidewalk(p1.position)
        assert geom.sidewalks.is_on_sidewalk(p2.position)

    assert min_dist > 0.35
