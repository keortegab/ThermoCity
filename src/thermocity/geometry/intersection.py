"""Unified 2D intersection geometry combining lanes, sidewalks, crossings, and pedestrian graph."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

from thermocity.config import GeometryConfig
from thermocity.geometry.crossings import CrossingSegment, PedestrianGraph, build_crossings_and_graph
from thermocity.geometry.road_network import APPROACH_TO_LANE, Lane, build_lanes
from thermocity.geometry.sidewalks import SidewalkGeometry, build_sidewalks


@dataclass(frozen=True)
class IntersectionGeometry:
    """Single source of truth for spatial coordinates, lanes, sidewalks, crossings, and graph."""

    config: GeometryConfig
    lanes: Dict[str, Lane]
    approach_to_lane: Dict[str, str]
    sidewalks: SidewalkGeometry
    crossings: Dict[str, CrossingSegment]
    graph: PedestrianGraph

    @property
    def domain_min(self) -> float:
        return -self.config.arm_length_m

    @property
    def domain_max(self) -> float:
        return self.config.arm_length_m


def build_intersection_geometry(cfg: GeometryConfig) -> IntersectionGeometry:
    """Construct complete intersection geometry from validated GeometryConfig."""
    lanes = build_lanes(cfg)
    sidewalks = build_sidewalks(cfg)
    crossings, graph = build_crossings_and_graph(cfg, lanes)
    return IntersectionGeometry(
        config=cfg,
        lanes=lanes,
        approach_to_lane=dict(APPROACH_TO_LANE),
        sidewalks=sidewalks,
        crossings=crossings,
        graph=graph,
    )
