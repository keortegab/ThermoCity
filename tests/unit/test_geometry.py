"""Verification tests for intersection geometry, lanes, sidewalks, and pedestrian graph."""

import numpy as np

from thermocity.config import load_config
from thermocity.geometry import build_intersection_geometry


def test_lanes_directions_and_bounds():
    cfg = load_config()
    geom = build_intersection_geometry(cfg.geometry)
    assert set(geom.lanes.keys()) == {"NB", "SB", "EB", "WB"}

    for lane_id, lane in geom.lanes.items():
        assert np.isclose(lane.length_m, 2.0 * cfg.geometry.arm_length_m)
        p0 = lane.position_at(0.0)
        p1 = lane.position_at(lane.length_m)
        assert np.isclose(np.linalg.norm(p1 - p0), lane.length_m)
        assert 0.0 < lane.stop_line_s < cfg.geometry.arm_length_m
        for interval in lane.conflict_intervals_s.values():
            assert 0.0 < interval[0] < interval[1] < lane.length_m


def test_crossings_cover_both_opposing_lanes():
    cfg = load_config()
    geom = build_intersection_geometry(cfg.geometry)
    assert len(geom.crossings) == 8

    for cid, seg in geom.crossings.items():
        assert len(seg.lanes_crossed) == 2
        assert np.isclose(seg.length_m, 2.0 * cfg.geometry.road_half_width_m)
        if seg.axis_crossed == "NS":
            assert set(seg.lanes_crossed) == {"NB", "SB"}
        else:
            assert set(seg.lanes_crossed) == {"EB", "WB"}
        assert set(seg.lane_conflict_s.keys()) == set(seg.lanes_crossed)


def test_pedestrian_graph_positive_edges_and_c4_symmetry():
    cfg = load_config()
    geom = build_intersection_geometry(cfg.geometry)
    graph = geom.graph

    for (u, v), edge in graph.edges.items():
        assert edge.length_m > 0.0
        assert (v, u) in graph.edges

    # Check C4 rotational symmetry of route counts and shortest lengths from each portal to stores
    portals = ["NW", "NE", "SE", "SW"]
    # Relative clockwise offsets: 0=same corner, 1=cw neighbor, 2=opposite, 3=ccw neighbor
    for offset in range(4):
        lengths = []
        counts = []
        for idx, p in enumerate(portals):
            target = portals[(idx + offset) % 4]
            routes = graph.enumerate_routes(f"portal_{p}", f"store_{target}", allow_unsignalized=True)
            assert len(routes) >= 1
            counts.append(len(routes))
            lengths.append(round(min(graph.route_length(r) for r in routes), 6))
        assert len(set(counts)) == 1
        assert len(set(lengths)) == 1
