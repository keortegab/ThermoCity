"""Signalized crosswalks, unsignalized desire-line crossings, and embedded pedestrian graph."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple

import numpy as np

from thermocity.config import GeometryConfig
from thermocity.geometry.road_network import Lane


@dataclass(frozen=True)
class CrossingSegment:
    """Roadway crossing segment connecting opposite sidewalks across both opposing lanes."""

    crossing_id: str
    kind: str  # "signalized" or "unsignalized"
    arm: str  # "N", "S", "E", "W"
    axis_crossed: str  # "NS" or "EW"
    lanes_crossed: Tuple[str, str]
    lane_conflict_s: Dict[str, Tuple[float, float]]
    node_a: str
    node_b: str
    pos_a: Tuple[float, float]
    pos_b: Tuple[float, float]
    length_m: float
    width_m: float

    def clamp_to_crossing_xy(self, x: float, y: float, margin: float = 0.0) -> Tuple[float, float]:
        """Fast scalar clamp inside this crossing corridor."""
        half_w = max(0.2, 0.5 * self.width_m - margin)
        if self.axis_crossed == "NS":
            x_min = min(self.pos_a[0], self.pos_b[0])
            x_max = max(self.pos_a[0], self.pos_b[0])
            y_c = self.pos_a[1]
            y_min, y_max = y_c - half_w, y_c + half_w
        else:
            x_c = self.pos_a[0]
            x_min, x_max = x_c - half_w, x_c + half_w
            y_min = min(self.pos_a[1], self.pos_b[1])
            y_max = max(self.pos_a[1], self.pos_b[1])
        cx = x_min if x < x_min else (x_max if x > x_max else x)
        cy = y_min if y < y_min else (y_max if y > y_max else y)
        return cx, cy

    def clamp_to_crossing(self, pos: np.ndarray, margin: float = 0.0) -> np.ndarray:
        """Clamp a pedestrian position inside this crossing corridor."""
        cx, cy = self.clamp_to_crossing_xy(float(pos[0]), float(pos[1]), margin=margin)
        return np.array([cx, cy], dtype=float)


@dataclass(frozen=True)
class GraphEdge:
    """Directed edge in the embedded pedestrian mobility graph."""

    u: str
    v: str
    length_m: float
    kind: str  # "sidewalk", "signalized_crossing", "unsignalized_crossing"
    crossing_id: str | None = None


@dataclass
class PedestrianGraph:
    """Embedded 2D graph of sidewalks, corners, portals, stores, and crossings."""

    nodes: Dict[str, Tuple[float, float]]
    edges: Dict[Tuple[str, str], GraphEdge]
    adjacency: Dict[str, List[GraphEdge]]
    crossings: Dict[str, CrossingSegment]
    _route_cache: Dict[Tuple[str, str, bool, int, float], List[List[str]]] = field(
        default_factory=dict, repr=False, compare=False
    )

    def node_pos(self, node_id: str) -> np.ndarray:
        return np.array(self.nodes[node_id], dtype=float)

    def enumerate_routes(
        self,
        origin_node: str,
        target_node: str,
        allow_unsignalized: bool = True,
        max_crossings: int = 2,
        max_length_factor: float = 1.65,
    ) -> List[List[str]]:
        """Enumerate simple feasible node-path routes from origin to target."""
        cache_key = (origin_node, target_node, allow_unsignalized, max_crossings, max_length_factor)
        cached = self._route_cache.get(cache_key)
        if cached is not None:
            return cached
        if origin_node == target_node:
            return [[origin_node]]

        # First find shortest path distance to set an intuitive detour bound
        raw_paths: List[Tuple[float, int, List[str]]] = []

        def dfs(curr: str, visited: set[str], path: List[str], dist: float, n_cross: int) -> None:
            if curr == target_node:
                raw_paths.append((dist, n_cross, list(path)))
                return
            for edge in self.adjacency[curr]:
                if edge.v in visited:
                    continue
                if edge.kind == "unsignalized_crossing" and not allow_unsignalized:
                    continue
                is_cross = edge.kind in ("signalized_crossing", "unsignalized_crossing")
                if is_cross and n_cross + 1 > max_crossings:
                    continue
                visited.add(edge.v)
                path.append(edge.v)
                dfs(edge.v, visited, path, dist + edge.length_m, n_cross + (1 if is_cross else 0))
                path.pop()
                visited.remove(edge.v)

        dfs(origin_node, {origin_node}, [origin_node], 0.0, 0)
        if not raw_paths:
            return []

        min_dist = min(p[0] for p in raw_paths)
        min_cross = min(p[1] for p in raw_paths)
        # Keep routes that do not backtrack excessively and have reasonable crossing count
        filtered = [
            path
            for dist, n_cross, path in sorted(raw_paths, key=lambda x: (x[0], x[1]))
            if dist <= min_dist * max_length_factor and n_cross <= max(min_cross, max_crossings)
        ]
        self._route_cache[cache_key] = filtered
        return filtered

    def route_edges(self, node_path: List[str]) -> List[GraphEdge]:
        """Return edge sequence for a given list of node IDs."""
        return [self.edges[(node_path[i], node_path[i + 1])] for i in range(len(node_path) - 1)]

    def route_length(self, node_path: List[str]) -> float:
        return sum(e.length_m for e in self.route_edges(node_path))


def build_crossings_and_graph(
    cfg: GeometryConfig,
    lanes: Dict[str, Lane],
) -> Tuple[Dict[str, CrossingSegment], PedestrianGraph]:
    """Build all 8 crossings and the embedded 2D pedestrian mobility graph."""
    arm = cfg.arm_length_m
    road_half = cfg.road_half_width_m
    sw_mid = road_half + 0.5 * cfg.sidewalk_width_m
    outer_sw = road_half + cfg.sidewalk_width_m
    cw_center = road_half + 0.5 * cfg.crosswalk_width_m
    mid_off = cfg.midblock_crossing_offset_m
    cross_len = 2.0 * road_half

    nodes: Dict[str, Tuple[float, float]] = {
        # External portals (C4 symmetric)
        "portal_NW": (-sw_mid, arm),
        "portal_SW": (-arm, -sw_mid),
        "portal_SE": (sw_mid, -arm),
        "portal_NE": (arm, sw_mid),
        # Corner sidewalk hubs
        "corner_NW": (-sw_mid, sw_mid),
        "corner_NE": (sw_mid, sw_mid),
        "corner_SE": (sw_mid, -sw_mid),
        "corner_SW": (-sw_mid, -sw_mid),
        # Establishment entrances
        "store_NW": (-outer_sw, outer_sw),
        "store_NE": (outer_sw, outer_sw),
        "store_SE": (outer_sw, -outer_sw),
        "store_SW": (-outer_sw, -outer_sw),
        # Curb waiting nodes at signalized crosswalks
        "curb_N_W": (-road_half, cw_center),
        "curb_N_E": (road_half, cw_center),
        "curb_S_W": (-road_half, -cw_center),
        "curb_S_E": (road_half, -cw_center),
        "curb_E_N": (cw_center, road_half),
        "curb_E_S": (cw_center, -road_half),
        "curb_W_N": (-cw_center, road_half),
        "curb_W_S": (-cw_center, -road_half),
        # Midblock sidewalk nodes & curb waiting nodes for desire-line crossings
        "mid_N_W": (-sw_mid, mid_off),
        "mid_N_E": (sw_mid, mid_off),
        "curb_desire_N_W": (-road_half, mid_off),
        "curb_desire_N_E": (road_half, mid_off),
        "mid_S_W": (-sw_mid, -mid_off),
        "mid_S_E": (sw_mid, -mid_off),
        "curb_desire_S_W": (-road_half, -mid_off),
        "curb_desire_S_E": (road_half, -mid_off),
        "mid_E_N": (mid_off, sw_mid),
        "mid_E_S": (mid_off, -sw_mid),
        "curb_desire_E_N": (mid_off, road_half),
        "curb_desire_E_S": (mid_off, -road_half),
        "mid_W_N": (-mid_off, sw_mid),
        "mid_W_S": (-mid_off, -sw_mid),
        "curb_desire_W_N": (-mid_off, road_half),
        "curb_desire_W_S": (-mid_off, -road_half),
    }

    crossings: Dict[str, CrossingSegment] = {}
    crossing_specs = [
        ("cross_N", "signalized", "N", "NS", ("NB", "SB"), "curb_N_W", "curb_N_E"),
        ("cross_S", "signalized", "S", "NS", ("NB", "SB"), "curb_S_W", "curb_S_E"),
        ("cross_E", "signalized", "E", "EW", ("EB", "WB"), "curb_E_N", "curb_E_S"),
        ("cross_W", "signalized", "W", "EW", ("EB", "WB"), "curb_W_N", "curb_W_S"),
        ("desire_N", "unsignalized", "N", "NS", ("NB", "SB"), "curb_desire_N_W", "curb_desire_N_E"),
        ("desire_S", "unsignalized", "S", "NS", ("NB", "SB"), "curb_desire_S_W", "curb_desire_S_E"),
        ("desire_E", "unsignalized", "E", "EW", ("EB", "WB"), "curb_desire_E_N", "curb_desire_E_S"),
        ("desire_W", "unsignalized", "W", "EW", ("EB", "WB"), "curb_desire_W_N", "curb_desire_W_S"),
    ]

    for cid, kind, arm_id, axis_c, lane_pair, na, nb in crossing_specs:
        crossings[cid] = CrossingSegment(
            crossing_id=cid,
            kind=kind,
            arm=arm_id,
            axis_crossed=axis_c,
            lanes_crossed=lane_pair,
            lane_conflict_s={
                lane_pair[0]: lanes[lane_pair[0]].conflict_intervals_s[cid],
                lane_pair[1]: lanes[lane_pair[1]].conflict_intervals_s[cid],
            },
            node_a=na,
            node_b=nb,
            pos_a=nodes[na],
            pos_b=nodes[nb],
            length_m=cross_len,
            width_m=cfg.crosswalk_width_m,
        )

    edges: Dict[Tuple[str, str], GraphEdge] = {}
    adjacency: Dict[str, List[GraphEdge]] = {n: [] for n in nodes}

    def add_undirected(u: str, v: str, kind: str = "sidewalk", crossing_id: str | None = None) -> None:
        pu = np.array(nodes[u], dtype=float)
        pv = np.array(nodes[v], dtype=float)
        dist = float(np.linalg.norm(pv - pu))
        for a, b in ((u, v), (v, u)):
            edge = GraphEdge(u=a, v=b, length_m=dist, kind=kind, crossing_id=crossing_id)
            edges[(a, b)] = edge
            adjacency[a].append(edge)

    # Quadrant NW sidewalks
    add_undirected("portal_NW", "mid_N_W")
    add_undirected("mid_N_W", "corner_NW")
    add_undirected("corner_NW", "mid_W_N")
    add_undirected("corner_NW", "store_NW")
    add_undirected("corner_NW", "curb_N_W")
    add_undirected("corner_NW", "curb_W_N")
    add_undirected("mid_N_W", "curb_desire_N_W")
    add_undirected("mid_W_N", "curb_desire_W_N")

    # Quadrant NE sidewalks
    add_undirected("portal_NE", "mid_E_N")
    add_undirected("mid_E_N", "corner_NE")
    add_undirected("corner_NE", "mid_N_E")
    add_undirected("corner_NE", "store_NE")
    add_undirected("corner_NE", "curb_N_E")
    add_undirected("corner_NE", "curb_E_N")
    add_undirected("mid_N_E", "curb_desire_N_E")
    add_undirected("mid_E_N", "curb_desire_E_N")

    # Quadrant SE sidewalks
    add_undirected("portal_SE", "mid_S_E")
    add_undirected("mid_S_E", "corner_SE")
    add_undirected("corner_SE", "mid_E_S")
    add_undirected("corner_SE", "store_SE")
    add_undirected("corner_SE", "curb_S_E")
    add_undirected("corner_SE", "curb_E_S")
    add_undirected("mid_S_E", "curb_desire_S_E")
    add_undirected("mid_E_S", "curb_desire_E_S")

    # Quadrant SW sidewalks
    add_undirected("portal_SW", "mid_W_S")
    add_undirected("mid_W_S", "corner_SW")
    add_undirected("corner_SW", "mid_S_W")
    add_undirected("corner_SW", "store_SW")
    add_undirected("corner_SW", "curb_S_W")
    add_undirected("corner_SW", "curb_W_S")
    add_undirected("mid_S_W", "curb_desire_S_W")
    add_undirected("mid_W_S", "curb_desire_W_S")

    # Crossings
    for cid, seg in crossings.items():
        edge_kind = "signalized_crossing" if seg.kind == "signalized" else "unsignalized_crossing"
        add_undirected(seg.node_a, seg.node_b, kind=edge_kind, crossing_id=cid)

    graph = PedestrianGraph(nodes=nodes, edges=edges, adjacency=adjacency, crossings=crossings)
    return crossings, graph
