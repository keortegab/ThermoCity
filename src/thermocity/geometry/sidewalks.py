"""Sidewalk quadrants, building corners, portals, establishments, and walkable constraints."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, Tuple

import numpy as np

from thermocity.config import GeometryConfig

QUADRANT_SIGNS: Dict[str, Tuple[int, int]] = {
    "NW": (-1, 1),
    "NE": (1, 1),
    "SE": (1, -1),
    "SW": (-1, -1),
}


@dataclass(frozen=True)
class EstablishmentSite:
    """Physical location metadata for one corner establishment."""

    establishment_id: str
    quadrant: str
    entrance_pos: Tuple[float, float]
    corner_node_id: str
    store_node_id: str


@dataclass(frozen=True)
class PortalSite:
    """External pedestrian entry/exit portal."""

    portal_id: str
    quadrant: str
    position: Tuple[float, float]
    node_id: str


@dataclass(frozen=True)
class SidewalkGeometry:
    """Sidewalk corridor dimensions and obstacle boundaries."""

    arm_length_m: float
    road_half_width_m: float
    sidewalk_width_m: float
    outer_sidewalk_m: float
    establishments: Dict[str, EstablishmentSite]
    portals: Dict[str, PortalSite]

    def clamp_to_sidewalk_xy(self, x: float, y: float, radius: float = 0.0) -> Tuple[float, float]:
        """Fast scalar projection onto the nearest valid sidewalk position."""
        sx = 1.0 if x >= 0.0 else -1.0
        sy = 1.0 if y >= 0.0 else -1.0

        r_in = self.road_half_width_m + radius
        r_out = self.outer_sidewalk_m - radius
        if r_in > r_out:
            mid = 0.5 * (self.road_half_width_m + self.outer_sidewalk_m)
            r_in = r_out = mid

        arm_max = self.arm_length_m
        ax = abs(x)
        ay = abs(y)

        ax1 = r_in if ax < r_in else (r_out if ax > r_out else ax)
        ay1 = r_in if ay < r_in else (arm_max if ay > arm_max else ay)
        x1 = sx * ax1
        y1 = sy * ay1
        d1 = (x - x1) * (x - x1) + (y - y1) * (y - y1)

        ax2 = r_in if ax < r_in else (arm_max if ax > arm_max else ax)
        ay2 = r_in if ay < r_in else (r_out if ay > r_out else ay)
        x2 = sx * ax2
        y2 = sy * ay2
        d2 = (x - x2) * (x - x2) + (y - y2) * (y - y2)

        if d1 <= d2:
            return x1, y1
        return x2, y2

    def clamp_to_sidewalk(self, pos: np.ndarray, radius: float = 0.0) -> np.ndarray:
        """Project a point onto the nearest valid sidewalk position (outside roadways & buildings)."""
        x_c, y_c = self.clamp_to_sidewalk_xy(float(pos[0]), float(pos[1]), radius=radius)
        return np.array([x_c, y_c], dtype=float)

    def is_on_sidewalk(self, pos: np.ndarray, tol: float = 1e-6) -> bool:
        """Check whether a point lies inside any of the four L-shaped sidewalks."""
        ax, ay = abs(float(pos[0])), abs(float(pos[1]))
        if ax > self.arm_length_m + tol or ay > self.arm_length_m + tol:
            return False
        if ax < self.road_half_width_m - tol or ay < self.road_half_width_m - tol:
            return False
        return (ax <= self.outer_sidewalk_m + tol) or (ay <= self.outer_sidewalk_m + tol)

    def obstacle_repulsion_xy(
        self,
        x: float,
        y: float,
        personal_radius: float,
        amplitude: float,
        repulsion_range: float,
    ) -> Tuple[float, float]:
        """Fast scalar exponential repulsion from nearby building corners."""
        if amplitude <= 0.0:
            return 0.0, 0.0

        sx = 1.0 if x >= 0.0 else -1.0
        sy = 1.0 if y >= 0.0 else -1.0
        ax = abs(x)
        ay = abs(y)
        r_out = self.outer_sidewalk_m

        dx_b = r_out - ax if r_out > ax else 0.0
        dy_b = r_out - ay if r_out > ay else 0.0
        cutoff = 3.0 * repulsion_range + personal_radius
        if dx_b > cutoff or dy_b > cutoff:
            return 0.0, 0.0
        dist_building = math.hypot(dx_b, dy_b)
        if dist_building < cutoff:
            if dist_building > 1e-9:
                nx = (-sx * dx_b) / dist_building
                ny = (-sy * dy_b) / dist_building
            else:
                inv_s2 = 0.7071067811865475
                nx, ny = -sx * inv_s2, -sy * inv_s2
            mag = amplitude * math.exp((personal_radius - dist_building) / repulsion_range)
            return mag * nx, mag * ny

        return 0.0, 0.0

    def obstacle_repulsion(
        self,
        pos: np.ndarray,
        personal_radius: float,
        amplitude: float,
        repulsion_range: float,
    ) -> np.ndarray:
        """Compute smooth exponential repulsion from nearby building corners and outer wall edges."""
        fx, fy = self.obstacle_repulsion_xy(
            float(pos[0]), float(pos[1]), personal_radius, amplitude, repulsion_range
        )
        return np.array([fx, fy], dtype=float)


def build_sidewalks(cfg: GeometryConfig) -> SidewalkGeometry:
    """Build symmetric 4-quadrant sidewalk geometry, portals, and store sites."""
    road_half = cfg.road_half_width_m
    outer_sw = road_half + cfg.sidewalk_width_m
    sw_mid = road_half + 0.5 * cfg.sidewalk_width_m
    arm = cfg.arm_length_m

    establishments: Dict[str, EstablishmentSite] = {}
    for quad, (sx, sy) in QUADRANT_SIGNS.items():
        establishments[quad] = EstablishmentSite(
            establishment_id=quad,
            quadrant=quad,
            entrance_pos=(sx * outer_sw, sy * outer_sw),
            corner_node_id=f"corner_{quad}",
            store_node_id=f"store_{quad}",
        )

    # C4 rotationally symmetric external portals, one per quadrant
    portal_coords = {
        "NW": (-sw_mid, arm),
        "SW": (-arm, -sw_mid),
        "SE": (sw_mid, -arm),
        "NE": (arm, sw_mid),
    }
    portals = {
        quad: PortalSite(
            portal_id=quad,
            quadrant=quad,
            position=pos,
            node_id=f"portal_{quad}",
        )
        for quad, pos in portal_coords.items()
    }

    return SidewalkGeometry(
        arm_length_m=arm,
        road_half_width_m=road_half,
        sidewalk_width_m=cfg.sidewalk_width_m,
        outer_sidewalk_m=outer_sw,
        establishments=establishments,
        portals=portals,
    )
